"""Game (box score + play-by-play) scraping.

Two sources, both written to <data_dir>/<slug>/<season>/<game_id>.json (the
mbb-game-data layout):

- Sidearm sites, ported from ncaa/games/game_utils.py (fetch_game_stats):
  game ids from the static stats page, falling back to the Playwright stats
  page's Game-By-Game tab; JSON from the site's /api/livestats endpoint.
- WMT sites (WMT_TEAMS), ported from ncaa/games/other_pbp.py: preferred path
  is wmt.games (partner-school stats index + api/statistics endpoints; covers
  Arkansas, whose own schedule page no longer exposes boxscore links, plus
  past seasons); fallback is boxscore links from the team's schedule page,
  each boxscore page yields a WMT game id; JSON from api.wmt.games.

Both drop the original hardcoded paths and os.chdir calls.
"""

import json
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import date as _date, datetime, timezone
from pathlib import Path
from typing import Callable, List, Optional, Tuple
from urllib.parse import urlparse, parse_qs

import requests
from bs4 import BeautifulSoup

from mbb.config import REPO_ROOT
from mbb.membership import normalize

logger = logging.getLogger(__name__)

GAME_DATA_DIR = REPO_ROOT.parent / "mbb-game-data"

# Teams whose games come from WMT (other_pbp.pbp_for_season's default list).
# 234 (Florida St) was removed: seminoles.com migrated from WMT to Sidearm.
WMT_TEAMS = {31, 147, 255, 312, 334, 365, 428, 463, 513, 523, 539, 328, 473, 626,
             674, 736, 742, 519, 746, 415, 648, 697}
# WMT teams whose schedule page needs browser headers and any /boxscore/ link.
WMT_DIRECT_TEAMS = {539, 463, 365, 77, 127, 742, 312, 559}
WMT_HOST_OVERRIDES = {463: "https://huskers.com"}  # Nebraska
# Teams whose only boxscore links live on the season-less bare schedule page
# (e.g. clemsontigers.com no longer serves /schedule/season/ or ?path= URLs).
# That page always shows the current season, so it is only used for it.
WMT_BARE_SCHEDULE_TEAMS = {147}

WMT_STATS_SITE = "https://wmt.games"
WMT_SCHOOLS_API = "https://wmt.games/api/schools"
WMT_TEAMS_API = "https://wmt.games/api/statistics/teams"

HEADERS = {'User-agent': 'Mozilla/5.0'}
BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "DNT": "1",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
}
WMT_API = ("https://api.wmt.games/api/statistics/games/{id}"
           "?with[0]=actions&with[1]=players&with[2]=plays&with[3]=drives&with[4]=penalties")


def resolve_game_data_dir(data_dir=None):
    """Resolve the game JSON directory: --data-dir flag, $MBB_GAME_DATA_DIR, or ../mbb-game-data."""
    return Path(data_dir or os.environ.get("MBB_GAME_DATA_DIR") or GAME_DATA_DIR)


def validate_season(season):
    """Raise ValueError unless season is 'YYYY-YY' with consecutive years (e.g. '2026-27')."""
    if not isinstance(season, str) or not re.fullmatch(r'\d{4}-\d{2}', season) \
            or int(season[5:7]) != (int(season[:4]) + 1) % 100:
        raise ValueError(f"Invalid season: '{season}' - expected format is 'YYYY-YY' (e.g., '2026-27')")


def slugify(team):
    """Directory slug, identical to game_utils.slugify (e.g. '539-penn-state')."""
    return str(team['ncaa_id']) + '-' + team['team'].lower().replace(" ", "-").replace('.', '').replace(
        ',', '').replace("'", "").replace(')', '').replace('(', '')


def _dedupe(ids):
    return list(dict.fromkeys(ids))


def fetch_game_ids_static(base_url, season):
    """Read legacy game tables and modern Sidearm box-score links without a browser."""
    r = requests.get(f"{base_url}/stats/{season}#game", headers=HEADERS, timeout=30)
    r.raise_for_status()
    html = BeautifulSoup(r.text, features="html.parser")
    section = html.find('section', {'id': 'game-team'})
    host = urlparse(base_url).netloc.lower().removeprefix('www.')
    sport_path = urlparse(base_url).path.rstrip('/') + '/'
    ids = []
    for anchor in (section or html).find_all('a', href=True):
        link = urlparse(anchor['href'])
        if link.netloc and link.netloc.lower().removeprefix('www.') != host:
            continue
        if section is None:
            if 'boxscore' not in link.path.lower():
                continue
            if '/sports/' in link.path and not link.path.startswith(sport_path):
                continue
        query = parse_qs(link.query)
        match = re.search(r'/boxscore/(\d+)(?:/|$)', link.path, re.I)
        game_id = match.group(1) if match else next(iter(query.get('id') or query.get('game_id') or []), None)
        if game_id and game_id.isdigit():
            ids.append(game_id)
    return _dedupe(ids)


def fetch_game_ids_playwright(browser, url, page_type='stats'):
        """Game ids from boxscore links on a rendered stats or schedule page.

        Waits for the boxscore links to appear (event-based) instead of a fixed
        sleep; falls back to the old 3s wait when no link appears by timeout
        (sites with different link markup)."""
        page = browser.new_page()
        try:
            page.goto(url)
            if page_type == 'stats':
                page.click("text=Game-By-Game")
            try:
                page.wait_for_selector("a[href*='boxscore']", timeout=10000, state='attached')
            except Exception:
                page.wait_for_timeout(3000)
            ids = []
            for link in page.locator("a[href*='boxscore']").all():
                href = link.get_attribute("href")
                if not href:
                    continue
                parts = href.rstrip("/").split("/")
                if parts and parts[-1].isdigit():
                    ids.append(parts[-1])
                elif '=' in href and href.split("=")[1].replace("&path", '').isdigit():
                    ids.append(href.split("=")[1].replace("&path", ''))
            return ids
        finally:
            page.close()


def fetch_game_json(domain, game_id):
    """Full livestats JSON for one game, or None."""
    url = f"https://{domain}/api/livestats?game_id={game_id}&detail=full"
    r = requests.get(url, headers=HEADERS, timeout=30)
    if r.status_code != 200:
        logger.debug('Sidearm game %s at %s returned HTTP %s', game_id, domain, r.status_code)
        return None
    try:
        return r.json()
    except ValueError:
        logger.debug('Sidearm game %s at %s returned non-JSON content (%s, %s bytes)',
                     game_id, domain, r.headers.get('Content-Type'), len(r.content))
        return None


def _schedule_links(html, host, team_id, direct):
    """Boxscore page URLs from one schedule page's HTML."""
    if direct:
        host = WMT_HOST_OVERRIDES.get(team_id, host)
        return [host + a['href'] for a in html.find_all('a', href=True) if '/boxscore/' in a['href']]
    links = [host + a['href'] for a in html.find_all('a', class_='schedule-event-link--boxscore')]
    if not links:
        # Newer schedule markup drops the class (e.g. New Mexico); take any boxscore link.
        links = [host + a['href'] for a in html.find_all('a', href=True) if '/boxscore/' in a['href']]
    return links


def _schedule_game_ids(base_url, season):
    """Game ids from a Sidearm season schedule page's boxscore links (requests-only).

    Only links whose own href carries the season are trusted: on sites that
    ignore the season parameter the page still leaks the current schedule's
    bare boxscore links (SEMO, Kansas), whose ids belong to the wrong season.
    """
    for url in (f"{base_url}/schedule/season/{season}/",
                f"{base_url}/schedule/{season}?path=mbball"):
        try:
            r = requests.get(url, headers=HEADERS, timeout=30)
        except requests.RequestException:
            continue
        if r.status_code != 200:
            continue
        ids = []
        for a in BeautifulSoup(r.text, "html.parser").find_all('a', href=True):
            href = a['href']
            if 'boxscore' not in href or season not in href:
                continue
            tail = href.rstrip("/").split("/")[-1]
            if tail.isdigit():
                ids.append(tail)
        if ids:
            return ids
    return []


def current_academic_season(today=None):
    """The calendar date's season, 'YYYY-YY' (the season spans July-June)."""
    d = today or _date.today()
    start = d.year if d.month >= 7 else d.year - 1
    return f"{start}-{(start + 1) % 100:02d}"


_wmt_school_domain_cache: Optional[dict] = None


def wmt_school_domains():
    """ncaa_school_id -> wmt.games stats domain for partner schools (cached)."""
    global _wmt_school_domain_cache
    if _wmt_school_domain_cache is None:
        try:
            r = requests.get(WMT_SCHOOLS_API, headers=HEADERS, timeout=30)
            data = r.json().get('data') or []
        except (requests.RequestException, ValueError, AttributeError) as e:
            logger.debug(f"wmt.games schools index failed: {e}")
            data = []
        _wmt_school_domain_cache = {int(s['ncaa_school_id']): s['domain']
                                    for s in data
                                    if s.get('ncaa_school_id') and s.get('domain')}
    return _wmt_school_domain_cache


def wmt_api_match_links(team, season):
    """Match-page URLs from wmt.games for a partner school, or [] if not covered.

    wmt.games is server-rendered: the school's /stats page links one
    /stats/season/<team_id> URL per sport (the current season by default, any
    later one via ?year=<end year>), and /api/statistics/teams/<team_id>/games
    lists that season's games with their ids. URLs already carry the WMT game
    id (wmt_game_id reads it straight out), and covers both Arkansas — whose
    own schedule page no longer exposes boxscore links — and past seasons.
    """
    team_id = int(team['ncaa_id'])
    domain = wmt_school_domains().get(team_id)
    if not domain:
        return []
    year = int(season[:4]) + 1
    r = requests.get(f"{WMT_STATS_SITE}/{domain}/stats", params={'year': year},
                     headers=HEADERS, timeout=30)
    r.raise_for_status()
    mbb_team_id = None
    for a in BeautifulSoup(r.text, "html.parser").find_all('a', href=True):
        m = re.match(rf"/{re.escape(domain)}/stats/season/(\d+)", a['href'])
        if not m:
            continue
        label = a.get_text(strip=True)
        if 'basketball' in label.lower() and re.search(r"(?<![a-z])men(?:[’']s)?\b", label.lower()):
            mbb_team_id = int(m.group(1))
            break
    if not mbb_team_id:
        logger.debug(f"no men's basketball team on wmt.games for {team['team']} {season}")
        return []
    r = requests.get(f"{WMT_TEAMS_API}/{mbb_team_id}/games", params={'per_page': 500},
                     headers=HEADERS, timeout=60)
    r.raise_for_status()
    games = (r.json() or {}).get('data') or []
    now = datetime.now(timezone.utc)
    links = []
    for g in games:
        if g.get('canceled') or g.get('postponed') or g.get('season_academic_year') != year:
            continue  # unscorable and wrong-season games can never yield JSON
        try:
            gd = datetime.fromisoformat(str((g.get('game_date_utc') or g.get('game_date'))).replace('Z', '+00:00'))
            if gd > now:
                continue  # future game: no data yet; a later run will rediscover it
        except (ValueError, TypeError):
            logger.debug(f"wmt.games game {g.get('id')} has no parseable date")
        links.append(f"{WMT_STATS_SITE}/{domain}/stats/match/full/{g['id']}")
    return links


def wmt_boxscore_links(team, season):
    """Boxscore page URLs for a WMT team's season.

    The wmt.games API path (wmt_api_match_links) is preferred — it covers most
    WMT teams, all seasons, and schools whose own schedule page stopped
    exposing boxscore links. Falls back to the team's schedule page for anyone
    else: tries the /schedule/season/ URL first; some Sidearm sites (e.g.
    Florida State) 404 it and only serve the older /schedule/YYYY-YY?path=mbball
    layout, so that is the fallback whenever the first URL fails or lists no
    links. A bare /schedule page is the last resort (bare pages cannot be
    season-parameterized, so only the current season uses one).
    """
    team_id = int(team['ncaa_id'])
    base = team['url']
    host = base.split('/sports/')[0]
    try:
        links = wmt_api_match_links(team, season)
        if links:
            return _dedupe(links)
    except requests.RequestException as e:
        logger.debug(f"wmt.games api discovery failed for {team['team']}: {e}")
    direct = team_id in WMT_DIRECT_TEAMS
    fetched = False
    last_status = ''
    links = []
    urls = [f"{base}/schedule/season/{season}/", f"{base}/schedule/{season}?path=mbball"]
    if team_id in WMT_BARE_SCHEDULE_TEAMS and season == current_academic_season():
        urls.append(f"{base}/schedule")
    for url in urls:
        headers = BROWSER_HEADERS if direct else None
        try:
            r = requests.get(url, headers=headers, timeout=30)
        except requests.RequestException as e:
            logger.debug(f"schedule page failed for {team['team']}: {url}: {e}")
            last_status = type(e).__name__
            continue
        fetched = fetched or r.status_code == 200
        if r.status_code != 200:
            logger.debug(f"schedule page returned {r.status_code} for {team['team']}: {url}")
            last_status = r.status_code
            continue
        page_links = _schedule_links(BeautifulSoup(r.text, "html.parser"), host, team_id, direct)
        links = page_links or links
        if page_links:
            break
    if not fetched:
        raise RuntimeError(f"schedule page returned {last_status}")
    return _dedupe(links)


def wmt_game_id(boxscore_url):
    """WMT game id from a boxscore page (anchor to wmt.games, else embedded JS), or None."""
    # wmt.games match URLs (/stats/match/full/<id>) already carry the game id.
    m = re.search(r'/stats/match/(?:full/)?(\d+)', boxscore_url)
    if m:
        return m.group(1)
    r = requests.get(boxscore_url, headers=BROWSER_HEADERS, timeout=30)
    soup = BeautifulSoup(r.text, "html.parser")
    tag = [a for a in soup.find_all("a", href=True)
           if "wmt.games" in a['href'] and "/stats/match/full/" in a['href']]
    if tag:
        return tag[0]['href'].split('/')[-1]
    matches = re.findall(r'/stats/match/(?:full/)?(\d+)', r.text)
    return matches[0] if matches else None


def fetch_wmt_game_json(game_id):
    """WMT game JSON, or None when it has no play-by-play (e.g. not yet played)."""
    response = requests.get(WMT_API.format(id=game_id), timeout=60)
    response.raise_for_status()
    game = response.json()
    if not isinstance(game, dict) or not isinstance(game.get('data'), dict):
        raise ValueError('WMT returned no game data')
    plays = (game.get('data') or {}).get('plays') or {}
    if 'data' not in plays:
        raise GameUnavailable('WMT has no play-by-play for this game')
    return game


class GameUnavailable(Exception):
    pass


@dataclass
class GameOutcome:
    team_id: int
    team: str
    found: int = 0
    saved: int = 0
    skipped: int = 0
    failed: int = 0
    unavailable: int = 0
    unavailable_refs: List[str] = field(default_factory=list)
    failed_refs: List[str] = field(default_factory=list)
    method: str = ''
    error: Optional[str] = None
    files: List[Path] = field(default_factory=list)

    @property
    def status(self):
        if self.error:
            return 'error'
        return 'ok' if self.found else 'zero'


class _NeedsBrowser(Exception):
    """Internal: the static stats page had nothing; Playwright fallback needed."""


class GameScraper:
    """Discovers and downloads game JSON for teams/seasons.

    scrape_all() runs three phases so the shared browser stays single-threaded
    (sync Playwright is not): (1) requests-only discovery in a thread pool,
    (2) Playwright discovery for teams whose static page had nothing,
    (3) game JSON fetches in the thread pool. scrape_team() remains as the
    single-team form; file writes land on unique paths, so workers share
    nothing else mutable — outcomes are assembled in the main thread.
    """

    def __init__(self, data_dir=None, headed=False, skip_existing=False, workers=6,
                 on_team: Optional[Callable[[GameOutcome], None]] = None):
        self.data_dir = resolve_game_data_dir(data_dir)
        self.headed = headed
        self.skip_existing = skip_existing
        self.workers = workers
        self.on_team = on_team
        self.results: List[GameOutcome] = []
        self._pw = None
        self._browser = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        browser, self._browser = self._browser, None
        playwright, self._pw = self._pw, None
        try:
            if browser is not None:
                browser.close()
        finally:
            if playwright is not None:
                playwright.stop()

    def _get_browser(self):
        if self._browser is None:
            from playwright.sync_api import sync_playwright
            playwright = sync_playwright().start()
            try:
                browser = playwright.chromium.launch(headless=not self.headed)
            except BaseException as exc:
                # A failed launch still leaves the sync driver's event loop
                # running. Stop it before another team's fallback starts.
                playwright.stop()
                if "Executable doesn't exist" in str(exc):
                    raise RuntimeError(
                        'Playwright Chromium is not installed. '
                        'Run `uv run playwright install chromium`, then retry.'
                    ) from exc
                raise
            self._pw, self._browser = playwright, browser
        return self._browser

    def discover(self, team, season):
        """Return (game_ids, method) for a Sidearm team, static page first then Playwright."""
        base_url = team['url']
        try:
            ids = fetch_game_ids_static(base_url, season)
            if ids:
                return _dedupe(ids), 'static'
        except requests.RequestException as e:
            logger.debug(f"static stats page failed for {team['team']}: {e}")
        ids = fetch_game_ids_playwright(self._get_browser(), f"{base_url}/stats/{season}")
        return _dedupe(ids), 'playwright'

    def _requests_discovery(self, team, season):
        """Phase 1 discovery: requests only. Raises _NeedsBrowser for the Playwright path.

        wmt.games coverage is driven by the live schools index (cached), which
        has grown past the hardcoded WMT_TEAMS set — schools it covers but the
        set predates (e.g. UCF, Auburn) go straight to the match-list API, and
        a team the index has dropped (e.g. Kansas) falls through to Sidearm
        livestats instead of fetching schedule-page links that no longer
        resolve to wmt matches."""
        team_id = int(team['ncaa_id'])
        try:
            wmt_domain = wmt_school_domains().get(team_id)
        except Exception as e:
            logger.debug(f"wmt.games schools index unavailable for discovery: {e}")
            wmt_domain = None
        try:
            if wmt_domain:
                refs = (wmt_boxscore_links(team, season) if team_id in WMT_TEAMS
                        else wmt_api_match_links(team, season))
                if refs:
                    return _dedupe(refs), 'wmt'
        except requests.RequestException as e:
            logger.debug(f"wmt.games discovery for {team['team']} {season}: {e}")
        try:
            ids = fetch_game_ids_static(team['url'], season)
        except requests.RequestException as e:
            logger.debug(f"request discovery for {team['team']}: {e} -> trying browser")
            raise _NeedsBrowser(team['team']) from e
        if ids:
            return _dedupe(ids), 'static'
        refs = _schedule_game_ids(team['url'], season)
        if refs:
            return _dedupe(refs), 'static'
        raise _NeedsBrowser(team['team'])

    def _fetch_one(self, team, season, ref, out_dir, domain,
                   method='static') -> Tuple[str, Optional[Path]]:
        """One game's JSON fetch: returns ('saved'|'skipped'|'failed', path).

        The fetch mechanism follows the discovery method, not the team id: a
        team that left wmt.games (Kansas) carries live ids fetchable over
        Sidearm livestats, while its team membership in WMT_TEAMS is stale."""
        cached_id = str(ref).split('&')[0] if method != 'wmt' else re.search(r'/stats/match/(?:full/)?(\d+)', str(ref))
        if method == 'wmt':
            cached_id = cached_id.group(1) if cached_id else None
        if self.skip_existing and cached_id and (out_dir / f'{cached_id}.json').exists():
            return 'skipped', None
        try:
            if method == 'wmt':
                game_id = wmt_game_id(ref)
                game_json = fetch_wmt_game_json(game_id) if game_id is not None else None
            else:
                game_id = str(ref).split('&')[0]
                game_json = fetch_game_json(domain, game_id) if game_id else None
        except GameUnavailable:
            return 'unavailable', None
        except (requests.RequestException, ValueError) as e:
            logger.debug(f"game {ref} fetch failed: {e}")
            return 'failed', None
        if not game_id or game_json is None:
            return 'failed', None
        if not valid_game_payload(game_json, team, season):
            logger.warning('Rejected game %s: sport, season, or participants did not match', game_id)
            return 'failed', None
        path = out_dir / f"{game_id}.json"
        if self.skip_existing and path.exists():
            return 'skipped', None
        out_dir.mkdir(parents=True, exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(game_json, f, ensure_ascii=False, indent=4)
        return 'saved', path

    def scrape_all(self, teams, season, on_discovery=None) -> List[GameOutcome]:
        """Pipelined run over all teams; returns outcomes in completion order.

        Phases: (1) requests-only discovery in a thread pool, (2) sequential
        Playwright discovery for teams the static page couldn't serve — with
        each team's game fetches queued into the same pool as its discovery
        finishes so downloads overlap the browser work, (3) a final blocking
        drain of any fetches still queued. Outcomes are finalized in the main
        thread (workers share nothing mutable), so on_team/on_discovery
        callbacks are safe.

        on_discovery(phase, done, total) fires per completed discovery for CLI
        progress; phase is 'requests' or 'playwright'.
        """
        outcomes = [GameOutcome(t['ncaa_id'], t['team']) for t in teams]
        discovered: List[Optional[Tuple[List[str], str]]] = [None] * len(teams)
        n = len(teams)

        def discover_job(i):
            try:
                return i, self._requests_discovery(teams[i], season), None
            except _NeedsBrowser as e:
                return i, None, ('browser', e)
            except Exception as e:
                return i, None, ('error', e)

        def fetch_job(i):
            refs = discovered[i][0] if discovered[i] else []
            if not refs:
                return i, []
            out_dir = self.data_dir / slugify(teams[i]) / season
            domain = urlparse(teams[i]['url']).netloc
            return i, [(self._fetch_one(teams[i], season, ref, out_dir, domain,
                                        discovered[i][1]), ref)
                       for ref in refs]

        def finalize(i, per):
            outcome = outcomes[i]
            if discovered[i]:
                outcome.method = discovered[i][1]
                outcome.found = len(per)
            for (status, path), _ref in per:
                if status == 'saved':
                    outcome.saved += 1
                    outcome.files.append(path)
                elif status == 'skipped':
                    outcome.skipped += 1
                elif status == 'unavailable':
                    outcome.unavailable += 1
                    outcome.unavailable_refs.append(str(_ref))
                else:
                    outcome.failed += 1
                    outcome.failed_refs.append(str(_ref))
            self.results.append(outcome)
            if self.on_team is not None:
                self.on_team(outcome)

        from concurrent.futures import (ThreadPoolExecutor, as_completed, wait,
                                        FIRST_COMPLETED)
        with ThreadPoolExecutor(max_workers=max(1, self.workers)) as pool:
            # Phase 1: requests-only discovery for every team.
            logger.info(f"discovering (static/wmt requests): {n} teams, {self.workers} workers")
            pending: dict = {}
            need_browser: List[int] = []
            done1 = 0
            for fut in as_completed([pool.submit(discover_job, i) for i in range(n)]):
                i, refs, err = fut.result()
                if err is None:
                    game_ids, method = refs
                    discovered[i] = (game_ids, method)
                elif err[0] == 'browser':
                    need_browser.append(i)
                else:
                    e = err[1]
                    outcomes[i].error = str(e).splitlines()[0] if str(e) else type(e).__name__
                done1 += 1
                if on_discovery is not None:
                    on_discovery('requests', done1, n)

            # Queue fetches for everything requests discovered, then overlap
            # the Playwright teams' discovery with those downloads.
            for i, di in enumerate(discovered):
                if di is not None and di[0]:
                    pending[pool.submit(fetch_job, i)] = i

            # Phase 2: Playwright discovery, sequential (one shared browser).
            if need_browser:
                logger.info(f"discovering (browser): {len(need_browser)} teams, sequential")
            for j, i in enumerate(need_browser, 1):
                team = teams[i]
                try:
                    refs, method = self.discover(team, season)
                    discovered[i] = (refs, method)
                except Exception as e:
                    detail = str(e).splitlines()[0] if str(e) else type(e).__name__
                    outcomes[i].error = ('Browser discovery timed out: ' + detail
                                         if type(e).__name__ == 'TimeoutError' else detail)
                if discovered[i]:
                    pending[pool.submit(fetch_job, i)] = i
                    # Stream any fetches that finished while the browser worked.
                    if pending:
                        done, _ = wait(set(pending), timeout=0, return_when=FIRST_COMPLETED)
                        for f in done:
                            (i_done, per) = f.result()
                            finalize(i_done, per)
                            del pending[f]
                if on_discovery is not None:
                    # Same denominator as phase 1 / the team lines: phases so
                    # far = requests-only teams (done1 minus browser teams) + browser done.
                    on_discovery('playwright', done1 - len(need_browser) + j, n)

            # Phase 3: block until all queued fetches finish, then finalize
            # the rest (teams whose discovery errored never enter the pool).
            if pending:
                done, _ = wait(set(pending))
                for f in done:
                    i, per = f.result()
                    finalize(i, per)
            for i in range(n):
                if discovered[i] is None:
                    finalize(i, [])
        return self.results

    def scrape_team(self, team, season) -> GameOutcome:
        """Sequential single-team convenience path."""
        return self.scrape_all([team], season)[0]

    def _record(self, outcome):
        self.results.append(outcome)
        if self.on_team is not None:
            self.on_team(outcome)


def valid_game_payload(payload, team, season):
    """Reject mismatched data using metadata exposed by the two providers."""
    start = int(season[:4])
    if not isinstance(payload, dict):
        return False
    if 'Game' in payload:
        game = payload['Game']
        if not isinstance(game, dict) or game.get('Type') != 'BasketballGame':
            return False
        # NCAA men's basketball has two regulation halves.
        if game.get('PeriodsRegulation') != 2:
            return False
        try:
            played = datetime.strptime(game['Date'], '%m/%d/%Y').date()
        except (ValueError, KeyError, TypeError):
            return False
        if not (_date(start, 7, 1) <= played < _date(start + 1, 7, 1)):
            return False
        names = {normalize(game.get(side, {}).get('Name') or '') for side in ('HomeTeam', 'VisitingTeam')}
        aliases = [team['team'], team.get('stats_name', ''), *team.get('aliases', [])]
        return any(normalize(name) in names for name in aliases if name)
    game = payload.get('data')
    if not isinstance(game, dict) or game.get('season_academic_year') != start + 1:
        return False
    return any(str(c.get('schoolId')) == str(team['ncaa_id']) for c in game.get('competitors', []))
