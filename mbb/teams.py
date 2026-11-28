"""Maintain candidate school URLs separately from verified men's basketball pages."""
import csv
from copy import deepcopy
import json
import re
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from mbb.config import TEAMS_FILE, URLBuilder
from mbb.games import validate_season

MEN = re.compile(r"(?<![a-z])men(?:[’']s)?\s+basketball", re.I)


def load(path=TEAMS_FILE):
    teams = json.loads(Path(path).read_text())
    ids = [int(t['ncaa_id']) for t in teams]
    if len(ids) != len(set(ids)):
        raise ValueError('Duplicate NCAA institution IDs in directory')
    return teams


def save(teams, path=TEAMS_FILE):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(teams, indent=2, ensure_ascii=False) + '\n')
    temporary.replace(path)
    fields = sorted({k for t in teams for k in t if k != 'scraper'})
    with path.with_suffix('.csv').open('w', newline='') as f:
        w = csv.DictWriter(f, fields, extrasaction='ignore')
        w.writeheader()
        w.writerows({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for k,v in t.items()} for t in teams)


def page_matches(html, season, kind='roster', url=''):
    """A page heading establishes season; the sport can also be explicit in its URL."""
    soup = BeautifulSoup(html, 'html.parser')
    headings = ' '.join(t.get_text(' ', strip=True) for t in soup.select('title, h1'))
    full = season[:4] + '-' + season[:2] + season[-2:]
    sport_url = bool(re.search(r'/(?:mens-basketball|mbball|mbkb|m-baskbl|m-basketbl)(?:/|$)', url))
    sport = MEN.search(headings) or (sport_url and 'basketball' in headings.lower() and not re.search(r"women[’']?s? basketball", headings, re.I))
    roster_markup = bool(soup.select('.roster-players-list .roster-list-item, .player-list-item'))
    selected_seasons = [n.get_text(' ', strip=True) for n in soup.select('select[name=season] option[selected]')]
    season_matches = season in headings or full in headings or any(value in (season, full) for value in selected_seasons)
    return bool(sport and (kind.lower() in headings.lower() or (kind == 'roster' and roster_markup)) and season_matches)


def verify(team, season, session=None):
    validate_season(season)
    session = session or requests.Session()
    session.headers.update({'User-Agent': 'Mozilla/5.0 (compatible; basketball-data/0.1)'})
    result = dict(team)
    result.update(status='unverified', verification_season=season,
                  verified_at=datetime.now(timezone.utc).isoformat())
    candidates = [team.get('url', '').rstrip('/')]
    errors = []
    response = None
    # If a migrated sport URL is gone, discover men's links from the athletics homepage.
    for initial in dict.fromkeys([team.get('url',''), urljoin(team.get('url',''), '/')]):
        if not initial:
            continue
        try:
            r = session.get(initial, timeout=20)
            if r.status_code != 200:
                errors.append(f'{r.status_code} {r.url}')
                continue
            response = r
            soup = BeautifulSoup(r.text, 'html.parser')
            for a in soup.select('a[href]'):
                href = urljoin(r.url, a['href'])
                if '/roster' in href and re.search(r'/(?:mens-basketball|mbball|mbkb|m-baskbl|m-basketbl)(?:/|$)', href):
                    base = re.sub(r'/\d{4}-\d{2,4}$', '', href.split('/roster')[0])
                    if urlparse(base).netloc == urlparse(r.url).netloc:
                        candidates.append(base)
            if len(set(candidates)) > 1 or initial == team.get('url'):
                break
        except requests.RequestException as exc:
            errors.append(str(exc))
    attempts = []
    for base in dict.fromkeys(candidates):
        if not base:
            continue
        for fmt in ['default', 'season_path', 'season_first', 'four_digit_year', 'year_only', 'query_season']:
            attempts.append((URLBuilder.build_url(base, season, fmt), base, fmt))
        attempts.append((base+'/roster', base, 'default'))
    for url, base, fmt in attempts:
        try:
            r = session.get(url, timeout=20)
            if r.status_code != 200:
                errors.append(f'{r.status_code} {r.url}')
                continue
            if not page_matches(r.text, season, url=r.url):
                continue
            soup = BeautifulSoup(r.text, 'html.parser')
            scraper = {'type': 'standard', 'url_format': fmt}
            if soup.select('.s-person-card--list'):
                scraper['type'] = 'person_card'
            elif soup.select('.player-list-item'):
                scraper['type'] = 'wmt_list'
            elif soup.select('script#__NUXT_DATA__'):
                scraper['type'] = 'nuxt_data'
            elif soup.select('table') and not soup.select('.sidearm-roster-player'):
                scraper['type'] = 'table'
            result.update(url=base, status='verified', roster_url=r.url,
                          scraper=scraper, verification_error='')
            result['verifications'] = {**team.get('verifications', {}), season: {
                'url': base, 'roster_url': r.url, 'scraper': scraper, 'verified_at': result['verified_at']}}
            from mbb.config import REPO_ROOT
            cache = REPO_ROOT/'ncaa/cache/pages'/season/f"{team['ncaa_id']}.html"
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(r.text)
            return result
        except requests.RequestException as exc:
            errors.append(str(exc))
    result['verification_error'] = ('; '.join(dict.fromkeys(errors))[:1200] or
        'No page heading confirms men’s basketball roster and the requested season')
    return result


def sync_ncaa(teams, season, divisions=('I', 'II', 'III'), session=None):
    """Fetch season membership; /teams IDs must never replace institution IDs."""
    validate_season(season)
    session = session or requests.Session()
    by_id = {int(t['ncaa_id']): deepcopy(t) for t in teams}
    matched = 0
    for division in divisions:
        url = 'https://stats.ncaa.org/team/inst_team_list'
        r = session.get(url, params={'academic_year': int(season[:4])+1,
            'division': {'I': 1, 'II': 2, 'III': 3}[division], 'conf_id': -1,
            'sport_code': 'MBB'}, timeout=30)
        r.raise_for_status()
        links = BeautifulSoup(r.text, 'html.parser').select('a[href]')
        links = [a for a in links if re.fullmatch(r'/teams/\d+', a['href'])]
        if not links:
            raise ValueError(f'NCAA returned no team links for Division {division}; directory preserved')
        for a in links:
            detail = session.get(urljoin(url, a['href']), timeout=30)
            detail.raise_for_status()
            # NCAA history links carry the stable institution ID after /history/.
            m = re.search(r'/teams/history/(?:MBB/)?(\d+)', detail.text)
            if not m:
                raise ValueError(f'Cannot identify NCAA institution for {a.get_text(strip=True)}; directory preserved')
            inst = int(m.group(1))
            t = by_id.get(inst, {'ncaa_id': inst, 'team': a.get_text(strip=True), 'url': '', 'status': 'candidate'})
            memberships = t.setdefault('memberships', {})
            memberships[season] = {'division': division, 'ncaa_team_id': int(a['href'].split('/')[-1]), 'source': r.url}
            by_id[inst] = t
            matched += 1
    return list(by_id.values()), matched


def select(teams, ids=None, division=None, season=None, verified=False):
    if ids:
        missing = set(ids) - {int(t['ncaa_id']) for t in teams}
        if missing:
            raise ValueError(f'Unknown team IDs: {sorted(missing)}')
        teams = [t for t in teams if int(t['ncaa_id']) in ids]
    if division:
        teams = [t for t in teams if t.get('memberships', {}).get(season, {}).get('division', t.get('division')) == division]
    teams = [dict(t, **{k:v for k,v in t.get('memberships', {}).get(season, {}).items() if k in ('division','conference')}) for t in teams]
    if verified:
        teams = [dict(t, **t['verifications'][season]) if season in t.get('verifications', {}) else t
                 for t in teams if season in t.get('verifications', {}) or
                 (t.get('status') == 'verified' and t.get('verification_season') == season)]
    return teams
