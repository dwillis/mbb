"""Season-specific Division I membership from ESPN's men's basketball directory."""
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import unicodedata
import requests
from mbb.config import REPO_ROOT

ESPN_TEAMS = 'https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/teams'


def normalize(name):
    name = unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode()
    return re.sub('[^a-z0-9]', '', name.lower().replace('state', 'st').replace('saint', 'st').replace('&', 'and').replace('university', ''))


def sync_espn(teams, season, session=None, payload=None):
    year = int(season[:4]) + 1
    source = f'{ESPN_TEAMS}?groups=50&limit=1000&enable=groups&season={year}'
    if payload is None:
        response = (session or requests).get(source, timeout=45)
        response.raise_for_status()
        payload = response.json()
    league = payload['sports'][0]['leagues'][0]
    if str(league.get('id')) != '41' or league.get('slug', 'mens-college-basketball') != 'mens-college-basketball' or league.get('season', {}).get('year') != year:
        raise ValueError('ESPN returned a different sport or season')
    rows = [(t, g['name']) for g in league['groups'] for t in g.get('teams', [])]
    ids = [str(t['id']) for t, _ in rows]
    if len(rows) < 300 or len(ids) != len(set(ids)):
        raise ValueError('ESPN Division I membership is empty, incomplete, or duplicated')
    overrides = json.loads((REPO_ROOT/'ncaa/teams/espn_id_overrides.json').read_text())
    data = deepcopy(teams)
    by_id = {t['ncaa_id']: t for t in data}
    by_name = {}
    for t in data:
        for name in [t['team'], *t.get('aliases', [])]:
            by_name.setdefault(normalize(name), set()).add(t['ncaa_id'])
    matched = set()
    now = datetime.now(timezone.utc).isoformat()
    for e, conference in rows:
        possible = by_name.get(normalize(e['location']), set())
        inst = overrides.get(str(e['id'])) or (next(iter(possible)) if len(possible) == 1 else None)
        if not inst or inst not in by_id:
            raise ValueError(f"Unmapped ESPN institution: {e['id']} {e['location']}; directory preserved")
        if inst in matched:
            raise ValueError(f'Duplicate institution mapping: {inst}')
        matched.add(inst)
        t = by_id[inst]
        t['espn_id'] = str(e['id'])
        t['espn_name'] = e['displayName']
        t['aliases'] = sorted(set(t.get('aliases', []) + [e['location'], e['displayName'], e.get('shortDisplayName', e['location'])]) - {t['team']})
        t.setdefault('memberships', {})[season] = {'division': 'I', 'conference': conference, 'source': source, 'retrieved_at': now, 'espn_id': str(e['id'])}
    for t in data:
        if t['ncaa_id'] not in matched:
            t.setdefault('memberships', {})[season] = {'division': None, 'listed': False, 'scope': 'Division I only', 'source': source, 'retrieved_at': now}
    return data, len(rows)
