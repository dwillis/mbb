"""ESPN men's basketball fallback. Provider IDs and raw schemas stay explicit."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
from pathlib import Path
import time
import requests
from mbb.models import Player
from mbb.parsing import FieldExtractors
from mbb.games import validate_season

BASE = 'https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball'


def get_json(url, path=None):
    if path and Path(path).exists():
        return json.loads(Path(path).read_text())
    for attempt in range(3):
        try:
            response = requests.get(url, timeout=35)
            response.raise_for_status()
            data = response.json()
            if path:
                path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
                temporary = path.with_suffix('.tmp')
                temporary.write_text(json.dumps(data, ensure_ascii=False))
                temporary.replace(path)
            return data
        except (requests.RequestException, ValueError):
            if attempt == 2:
                raise
            time.sleep(0.5 * (attempt+1))


def valid_identity(data, team, season):
    return (data.get('season', {}).get('year') == int(season[:4])+1 and
            str(data.get('team', {}).get('id')) == str(team['espn_id']) and
            ('~l:41~' in data.get('team', {}).get('uid', '~l:41~')))


def roster(team, season, cache_dir=None):
    validate_season(season)
    url = f"{BASE}/teams/{team['espn_id']}/roster?season={int(season[:4])+1}"
    path = Path(cache_dir)/f"{team['espn_id']}.json" if cache_dir else None
    data = get_json(url, path)
    if not valid_identity(data, team, season):
        raise ValueError('ESPN roster identity or season mismatch')
    return parse_roster(data, team, season), url


def parse_roster(data, team, season):
    rows = []
    athletes = data.get('athletes', [])
    if athletes and 'items' in athletes[0]:
        athletes = [a for group in athletes for a in group.get('items', [])]
    for athlete in athletes:
        name = athlete.get('displayName') or athlete.get('fullName')
        if not name:
            continue
        birth = athlete.get('birthPlace') or {}
        hometown = ', '.join(birth[k] for k in ['city','state','country'] if birth.get(k) and not (k=='country' and birth[k] in ['USA','United States']))
        experience = (athlete.get('experience') or {}).get('displayValue', '')
        links = [a['href'] for a in athlete.get('links', []) if 'playercard' in a.get('rel', [])]
        rows.append(Player(team_id=team['ncaa_id'], team=team['team'], season=season,
            player_id='espn:'+str(athlete['id']), name=name, jersey=str(athlete.get('jersey','')),
            position=(athlete.get('position') or {}).get('abbreviation',''),
            height=athlete.get('displayHeight',''), year=FieldExtractors.normalize_academic_year(experience),
            hometown=hometown, url=links[0] if links else ''))
    rows = list({p.player_id:p for p in rows}.values())
    if not 5 <= len(rows) <= 40:
        raise ValueError(f'Implausible ESPN roster count: {len(rows)}')
    return rows


def schedule(team, season, cache_dir=None):
    validate_season(season)
    url = f"{BASE}/teams/{team['espn_id']}/schedule?season={int(season[:4])+1}"
    path = Path(cache_dir)/f"{team['espn_id']}.json" if cache_dir else None
    data = get_json(url, path)
    if not valid_identity(data, team, season):
        raise ValueError('ESPN schedule identity or season mismatch')
    completed, upcoming = [], []
    for event in data.get('events', []):
        if event.get('season', {}).get('year') != int(season[:4])+1:
            raise ValueError('ESPN schedule contains a different season')
        competition = event['competitions'][0]
        competitors = {str(c.get('id') or c['team']['id']) for c in competition.get('competitors', [])}
        if str(team['espn_id']) not in competitors:
            raise ValueError('ESPN schedule contains a different team')
        (completed if competition.get('status',{}).get('type',{}).get('completed') else upcoming).append(event)
    return completed, upcoming, url


def valid_summary(data, event, season):
    header = data.get('header', {})
    if str(header.get('id')) != str(event['id']) or header.get('season',{}).get('year') != int(season[:4])+1:
        return False
    if not header.get('uid','').startswith('s:40~l:41~'):
        return False
    competitions = header.get('competitions', [])
    if not competitions or not competitions[0].get('status',{}).get('type',{}).get('completed'):
        return False
    actual = {str(c['id']) for c in competitions[0].get('competitors', [])}
    expected = {str(c['id']) for c in event['competitions'][0].get('competitors', [])}
    return actual == expected and bool(data.get('boxscore',{}).get('players'))


def collect_games(teams, season, data_dir, workers=8, cache_dir=None, on_team=None):
    """One raw file per unique completed event, with per-team manifest references."""
    directory = Path(data_dir)/'espn'/season
    directory.mkdir(parents=True, exist_ok=True)
    manifests = {}
    events = {}
    def discover(team):
        done, upcoming, url = schedule(team, season, cache_dir)
        return team, done, upcoming, url
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(discover,t):t for t in teams}
        for future in as_completed(futures):
            team=futures[future]; inst=team['ncaa_id']
            try:
                team,done,upcoming,url=future.result()
                manifests[inst] = {'team_id':inst,'team':team['team'],'source':'espn','source_url':url,
                    'completed':len(done),'upcoming':len(upcoming),'event_ids':[e['id'] for e in done],
                    'saved':0,'skipped':0,'failed':0,'without_play_by_play':0,'files':[],'errors':[]}
                for e in done:events[e['id']]=e
            except Exception as exc:
                manifests[inst]={'team_id':inst,'team':team['team'],'source':'espn','error':str(exc),'failed':1,'files':[]}
            if on_team:on_team('schedule',len(manifests),len(teams))
    def download(event):
        path = directory/f"{event['id']}.json"
        existed = path.exists()
        data = get_json(f"{BASE}/summary?event={event['id']}",path)
        if not valid_summary(data,event,season):
            path.unlink(missing_ok=True)
            raise ValueError('Summary sport, season, participants, final status, or box score mismatch')
        return str(path), 'skipped' if existed else 'saved', not bool(data.get('plays'))
    outcomes={}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(download,e):e for e in events.values()}
        for n,future in enumerate(as_completed(futures),1):
            event=futures[future]
            try:outcomes[event['id']]=future.result()
            except Exception as exc:outcomes[event['id']]=(None,'failed',str(exc))
            if on_team:on_team('games',n,len(events))
    for manifest in manifests.values():
        for event_id in manifest.get('event_ids',[]):
            path,status,detail=outcomes[event_id]
            manifest[status]+=1
            if path:
                manifest['files'].append(path)
                if detail:manifest['without_play_by_play']+=1
            else:manifest['errors'].append({'event_id':event_id,'error':detail})
    return list(manifests.values())


def supplement_missing(players, fallback):
    """Fill missing fields only, matching season-validated players by normalized name."""
    from mbb.membership import normalize
    lookup={normalize(p.name):p for p in fallback}
    filled={}
    for player in players:
        other=lookup.get(normalize(player.name))
        if not other:
            continue
        for field in ['jersey','position','height','year','hometown']:
            if not getattr(player,field) and getattr(other,field):
                setattr(player,field,getattr(other,field))
                filled[field]=filled.get(field,0)+1
    return filled
