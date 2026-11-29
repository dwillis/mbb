"""WBB-compatible, 60-column team game logs from local Sidearm/WMT JSON.

Reads the downloader's raw team/season directories directly, or a WBB-style
archive index when present. Percentages are fractions to three decimal places;
SRS/SOS fields remain NA. MBB overtime starts after two regulation halves.
No network access is needed and WBB is not a runtime dependency.
"""

import csv
import json
from pathlib import Path

from mbb.games import resolve_game_data_dir, validate_season
from mbb.config import TEAMS_FILE
from mbb.membership import normalize
from mbb import metadata as game_metadata, team_baskets
from datetime import datetime

MANIFEST_PATH = "data/teams.json"
DIVISION_KEYS = {'I': ('d1.json', 'i'), 'II': ('d2.json', 'ii'),
                 'III': ('d3.json', 'iii')}

# One team-side stat block, shared by the Team and Opponent halves of each row.
# The model CSV names the team half's effective-FG column "EFGPCT" (no prefix),
# while the opponent half keeps the prefix (OpponentEFGPCT).
_STAT_BLOCK = ['FG', 'FGA', 'FGPCT', '3P', '3PA', '3PPCT', '2P', '2PA', '2PPCT',
               'EFGPCT', 'FT', 'FTA', 'FTPCT', 'OffRebounds', 'DefRebounds',
               'TotalRebounds', 'Assists', 'Steals', 'Blocks', 'Turnovers',
               'PersonalFouls']

FIELDS = (['Season', 'Game', 'Date', 'GameType', 'TeamFullName', 'Opponent',
           'HomeAway', 'W_L', 'TeamScore', 'OpponentScore', 'OT']
          + ['EFGPCT' if c == 'EFGPCT' else 'Team' + c for c in _STAT_BLOCK]
          + ['Opponent' + c for c in _STAT_BLOCK]
          + ['URL', 'Conference', 'Team',
             'TeamSRS', 'TeamSOS', 'OpponentSRS', 'OpponentSOS'])

STAT_KEYS = ('fg', 'fga', 'pm', 'pa', 'ftm', 'fta', 'orb', 'drb', 'trb',
             'ast', 'stl', 'blk', 'to', 'pf')


def season_year(season):
    """Short year for the output filename: '2025-26' -> '26'."""
    return season[-2:]


def output_name(season, division):
    """Default output filename: mbblogs{year}_i|ii|iii.csv."""
    return f"mbblogs{season_year(season)}_{DIVISION_KEYS[division][1]}.csv"


# ---------------------------------------------------------------- manifest

def load_manifest(data_dir, teams_file=None, season=None):
    """Use the archive manifest when present, otherwise MBB's team directory."""
    path = Path(teams_file) if teams_file else Path(data_dir) / MANIFEST_PATH
    if not path.exists() and teams_file is None:
        path = TEAMS_FILE
    with open(path) as f:
        teams = json.load(f)
    manifest = {}
    for team in teams:
        if team.get('ncaa_id') is None:
            continue
        membership = team.get('memberships', {}).get(season, {})
        manifest[int(team['ncaa_id'])] = dict(team, **{
            k:v for k,v in membership.items() if k in ('conference','division')})
    return manifest


# ------------------------------------------------------------ stat parsing

def _num(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _split_range(s):
    """'49-110' -> (49, 110); anything else -> (None, None)."""
    if not isinstance(s, str) or '-' not in s:
        return None, None
    made, _, att = s.partition('-')
    try:
        return int(made), int(att)
    except ValueError:
        return None, None


def _blank_stats():
    return {key: None for key in STAT_KEYS}


def _sidearm_team_stats(side):
    """Box-score totals from a Sidearm Stats.<Team>.Totals block."""
    stats = _blank_stats()
    vals = ((side or {}).get('Totals') or {}).get('Values') or {}
    stats['fg'], stats['fga'] = _split_range(vals.get('Fgam'))
    stats['pm'], stats['pa'] = _split_range(vals.get('Tpam'))
    stats['ftm'], stats['fta'] = _split_range(vals.get('Ftma'))
    for key, field in (('OffensiveRebounds', 'orb'), ('DefensiveRebounds', 'drb'),
                       ('TotalRebounds', 'trb'), ('Assists', 'ast'),
                       ('Steals', 'stl'), ('Blocks', 'blk'),
                       ('Turnovers', 'to'), ('PersonalFouls', 'pf')):
        stats[field] = _num(vals.get(key))
    return stats


def _wmt_team_stats(competitor):
    """One WMT competitor's team totals (period-0 row, else periods summed)."""
    entries = competitor.get('teamStats') or []
    totals = None
    for ts in entries:
        if ts.get('period') == 0:
            totals = ts.get('statistic') or {}
            break
    if totals is None:
        # Older or partial payloads: sum the per-period stats instead.
        totals = {}
        for ts in entries:
            for key, value in (ts.get('statistic') or {}).items():
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    totals[key] = totals.get(key, 0) + value

    def g(key):
        return _num(totals.get(key))

    return {
        'fg': g('sFieldGoalsMade'), 'fga': g('sFieldGoalsAttempted'),
        'pm': g('sThreePointFieldGoalsMade'),
        'pa': g('sThreePointFieldGoalsAttempted'),
        'ftm': g('sFreeThrowsMade'), 'fta': g('sFreeThrowsAttempted'),
        'orb': g('sOffensiveRebounds'), 'drb': g('sDefensiveRebounds'),
        'trb': g('sTotalRebounds'), 'ast': g('sAssists'), 'stl': g('sSteals'),
        'blk': g('sBlocks'), 'to': g('sTurnovers'), 'pf': g('sPersonalFouls'),
    }


def _parse_game_json(data):
    """Box scores, feed names, scores and period counts for one raw game file.

    Returns {'home': ..., 'visitor': ...} dicts (each with 'name', 'score',
    'periods', 'stats'), or None when the payload matches neither format.
    """
    if isinstance(data, dict) and isinstance(data.get('Game'), dict):
        game = data['Game']
        sides = {}
        for key, side in (('HomeTeam', 'home'), ('VisitingTeam', 'visitor')):
            info = game.get(key) or {}
            sides[side] = {
                'name': info.get('Name'),
                'school_id': _num(info.get('NcaaSchoolCode')),
                'score': _num(info.get('Score')),
                'periods': len(info.get('PeriodScores') or []),
                'stats': _sidearm_team_stats((data.get('Stats') or {}).get(key) or {}),
            }
        return sides
    if isinstance(data, dict) and isinstance(data.get('data'), dict) \
            and isinstance(data['data'].get('competitors'), list):
        sides = {}
        for comp in data['data']['competitors']:
            periods = [ts.get('period') for ts in (comp.get('teamStats') or [])
                       if ts.get('period')]  # drops the period-0 totals row
            sides['home' if comp.get('homeTeam', comp.get('homeContest')) else 'visitor'] = {
                'name': comp.get('nameTabular'),
                'school_id': _num(comp.get('schoolId')),
                'score': _num(comp.get('score')),
                'periods': max([_num(p) or 0 for p in periods] +
                               [_num(data['data'].get('periods_played')) or 0,
                                2 + (_num(data['data'].get('overtime_periods_played')) or 0)]),
                'stats': _wmt_team_stats(comp),
            }
        return sides if {'home', 'visitor'} <= set(sides) else None
    return None


def _resolve_sides(entry, parsed):
    """Decide which parsed side ('home'/'visitor') belongs to the manifest ids.

    Returns (home_id, visitor_id, home_key, visitor_key): the ids the two
    parsed sides belong to and which parsed side each is. WMT competitors
    carry a schoolId matching the manifest directly; otherwise the parsed
    scores are matched against the index's hs/vs (extracted from the same
    file). Falls back to the index order when neither works, and the index
    ids double as the fallback when the payload is missing or unreadable.
    """
    home_id, visitor_id = entry.get('h'), entry.get('v')
    home_key, visitor_key = 'home', 'visitor'

    home = (parsed or {}).get('home') or {}
    visitor = (parsed or {}).get('visitor') or {}
    home_score, visitor_score = home.get('score'), visitor.get('score')
    hs, vs = entry.get('hs'), entry.get('vs')
    if home_score is not None and visitor_score is not None and hs is not None:
        if (home_score, visitor_score) == (hs, vs):
            return home_id, visitor_id, 'home', 'visitor'
        if (home_score, visitor_score) == (vs, hs):
            return visitor_id, home_id, 'home', 'visitor'
    return home_id, visitor_id, home_key, visitor_key


# --------------------------------------------------------------- row fields

def _pct(made, att):
    if made is None or not att:
        return None
    return round(made / att, 3)


def _stat_block_values(stats):
    """Stat values in _STAT_BLOCK order for one team-side."""
    fg, fga, pm, pa = stats['fg'], stats['fga'], stats['pm'], stats['pa']
    twos_made = twos_att = None
    if None not in (fg, fga, pm, pa):
        twos_made, twos_att = fg - pm, fga - pa
    efg = None
    if fg is not None and fga:
        efg = round((fg + 0.5 * (pm or 0)) / fga, 3)
    return [fg, fga, _pct(fg, fga), pm, pa, _pct(pm, pa),
            twos_made, twos_att, _pct(twos_made, twos_att), efg,
            stats['ftm'], stats['fta'], _pct(stats['ftm'], stats['fta']),
            stats['orb'], stats['drb'], stats['trb'], stats['ast'],
            stats['stl'], stats['blk'], stats['to'], stats['pf']]


def _stat_fields(stats, prefix):
    """One team or opponent stat block, keyed with the model's column names.
    The team half's effective-FG column is named EFGPCT, without the prefix."""
    fields = {}
    for label, value in zip(_STAT_BLOCK, _stat_block_values(stats)):
        if label == 'EFGPCT':
            fields['EFGPCT' if prefix == 'Team' else 'OpponentEFGPCT'] = value
        else:
            fields[f"{prefix}{label}"] = value
    return fields


def _ot_label(periods):
    """'OT', '2OT', ... from total periods played (2 halves = regulation)."""
    if not periods or periods <= 2:
        return ''
    return 'OT' if periods == 3 else f'{periods - 2}OT'


# -------------------------------------------------------------- log builder

def _season_window(season):
    """(start_date, end_date) a game's d8 must fall in: July 1 through June 30.
    Guards against mis-filed raw payloads (a closed school's folder holding
    old games) leaking stale dates into a season's log."""
    start = int(season[:4])
    return (f"{start}-07-01", f"{start + 1}-06-30")


def _build_indexed_game_logs(season, division, data_dir=None, teams_file=None, metadata=None):
    """Build the game log rows for one division and season.

    Returns (rows, info); rows are dicts keyed by FIELDS, ordered by team
    name then game date, and info carries summary counters for the CLI.
    """
    data_dir = Path(resolve_game_data_dir(data_dir))
    index_file = data_dir / 'index' / 'seasons' / season / DIVISION_KEYS[division][0]
    if not index_file.exists():
        raise FileNotFoundError(f"No division index for {season}: {index_file}")
    with open(index_file) as f:
        entries = json.load(f).get('games', [])
    window_start, window_end = _season_window(season)
    all_entries = len(entries)
    entries = [e for e in entries
               if window_start <= (e.get('d8') or '') <= window_end]
    manifest = load_manifest(data_dir, teams_file, season)
    metadata = metadata or game_metadata.load_metadata(season, manifest)
    division_ids = {tid for tid, team in manifest.items()
                    if team.get('division') == division}

    # Raw files are shared between a team's row and its opponent's, so each
    # file is read, parsed and id-mapped once per run.
    parsed_cache = {}
    side_map_cache = {}
    metadata_cache = {}
    unreadable = 0
    for entry in entries:
        entry['_metadata'] = game_metadata.merge(metadata.lookup(entry.get('d8'), entry.get('h'), entry.get('v')),
            {k:entry[k] for k in ['exhibition','neutral','home_id','conference_game'] if k in entry})
        if entry.get('src'):
            entry['url'] = (data_dir / entry['src']).resolve().as_uri()
        src = entry.get('src')
        if not src or src in parsed_cache:
            continue
        parsed_cache[src] = None
        try:
            with open(data_dir / src) as f:
                raw = json.load(f)
                parsed_cache[src] = _parse_game_json(raw)
                entry['_metadata'] = game_metadata.merge(entry['_metadata'],game_metadata.from_raw(raw,entry.get('url','')))
        except (OSError, json.JSONDecodeError):
            unreadable += 1
        metadata_cache[src] = entry['_metadata']
        if parsed_cache[src] is not None:
            side_map_cache[src] = _resolve_sides(entry, parsed_cache[src])

    # Games per division team, in one entry per (team, game).
    team_games = {tid: [] for tid in division_ids}
    for entry in entries:
        for key in ('h', 'v'):
            if entry.get(key) in team_games:
                team_games[entry[key]].append(entry)

    rows = []
    rows_without_box = 0
    for tid in sorted(team_games,
                      key=lambda t: (manifest[t].get('team') or '').lower()):
        games = sorted(team_games[tid],
                       key=lambda entry: (entry.get('d8') or '', str(entry.get('id'))))
        for game_no, entry in enumerate(games, start=1):
            src = entry.get('src') or ''
            if src in side_map_cache:
                home_id, visitor_id, home_key, visitor_key = side_map_cache[src]
            else:
                home_id, visitor_id = entry.get('h'), entry.get('v')
                home_key, visitor_key = 'home', 'visitor'
            if src in metadata_cache:
                entry['_metadata'] = game_metadata.merge(entry.get('_metadata',{}),metadata_cache[src])
            parsed = parsed_cache.get(src)
            if parsed is None:
                rows_without_box += 1
            rows.append(_row(entry, tid, parsed, manifest, season, game_no,
                             home_id, visitor_id, home_key, visitor_key))

    info = {
        'season': season,
        'division': division,
        'teams': len(team_games),
        'indexed_games': all_entries,
        'entries_outside_season_window': all_entries - len(entries),
        'rows': len(rows),
        'rows_without_box_score': rows_without_box,
        'files_unreadable': unreadable,
        'data_dir': data_dir,
        **_metadata_counts(rows),
    }
    return rows, info


def _row(entry, team_id, parsed, manifest, season, game_no,
         home_id, visitor_id, home_key, visitor_key):
    """One team's game-log row for one index entry."""
    team = manifest.get(team_id, {})
    team_name = team.get('team') or ''
    my_conf = team.get('conference') or ''
    is_home = home_id == team_id
    opp_id = visitor_id if is_home else home_id
    opp = manifest.get(opp_id)
    if opp is not None:
        opp_name, opp_conf = opp.get('team') or '', opp.get('conference') or ''
    else:
        opp_name, opp_conf = entry.get('vn' if is_home else 'hn') or '', ''

    my_side = (parsed or {}).get(home_key if is_home else visitor_key) or {}
    opp_side = (parsed or {}).get(visitor_key if is_home else home_key) or {}

    # The raw feed is authoritative on scores when it carries both sides;
    # otherwise fall back to the index scores for the row's team.
    if my_side.get('score') is not None and opp_side.get('score') is not None:
        team_score = my_side['score']
        opp_score = opp_side['score']
        got_scores = True
    else:
        team_score = entry.get('hs' if is_home else 'vs')
        opp_score = entry.get('vs' if is_home else 'hs')
        got_scores = team_score is not None and opp_score is not None

    my_stats = my_side.get('stats') or _blank_stats()
    opp_stats = opp_side.get('stats') or _blank_stats()

    meta = entry.get('_metadata',{})
    if meta.get('exhibition') is True:
        game_type = 'EXH'
    elif meta.get('exhibition') is None:
        game_type = 'UNKNOWN'
    elif meta.get('conference_game') is True or (meta.get('conference_game') is None and my_conf and opp_conf and my_conf == opp_conf):
        game_type = 'REG (Conf)'
    else:
        game_type = 'REG (Non-Conf)'

    my_periods = my_side.get('periods')
    if not my_periods:
        my_periods = len(entry.get('hp' if is_home else 'vp') or [])

    row = {
        'Season': f"{season[:4]}-{int(season[:4]) + 1}",
        'Game': game_no,
        'Date': entry.get('d8') or '',
        'GameType': game_type,
        'TeamFullName': team_name or (my_side.get('name') or ''),
        'Opponent': opp_name or (opp_side.get('name') or ''),
        'HomeAway': ('N' if meta.get('neutral') is True else
                     ('?' if meta.get('neutral') is None else
                      ('' if (meta.get('home_id',home_id) == team_id) else '@'))),
        'W_L': ('W' if (got_scores and team_score > opp_score)
                else ('L' if got_scores else '')),
        'TeamScore': team_score,
        'OpponentScore': opp_score,
        'OT': _ot_label(my_periods),
        'URL': entry.get('url') or '',
        'Conference': my_conf,
        'Team': team_name or (my_side.get('name') or ''),
        'TeamSRS': 'NA', 'TeamSOS': 'NA', 'OpponentSRS': 'NA', 'OpponentSOS': 'NA',
    }
    row.update(_team_id=team_id,_opponent_id=opp_id,
               _game_key=game_metadata.key(entry.get('d8',''),home_id,visitor_id),
               _exhibition=meta.get('exhibition'),_neutral=meta.get('neutral'),
               _metadata_sources=meta.get('sources',[]),_metadata_conflicts=meta.get('conflicts',[]),
               _opponent_division=opp.get('division') if opp else None,
               _minutes=40+5*max(0,(my_periods or 2)-2))
    row.update(_stat_fields(my_stats, 'Team'))
    row.update(_stat_fields(opp_stats, 'Opponent'))
    row['_verified_team_points']=team_baskets.points(row,'Team')
    row['_verified_opponent_points']=team_baskets.points(row,'Opponent')
    for prefix in ('Team','Opponent'):
        record=team_baskets.match(row,prefix)
        if record:row['_metadata_sources']=sorted(set(row['_metadata_sources']+record['sources']))
    return row


# ----------------------------------------------------------------- writing

def write_game_logs(rows, path):
    """Write the game log rows as CSV; returns the path."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)
    return path


def _game_date(data):
    if isinstance(data.get('Game'), dict):
        text = data['Game'].get('Date') or ''
        for fmt in ('%m/%d/%Y', '%Y-%m-%d'):
            try:
                return datetime.strptime(text, fmt).date().isoformat()
            except ValueError:
                pass
        return ''
    game = data.get('data') or {}
    return (game.get('game_date') or game.get('game_date_utc') or '')[:10]


def _name_index(manifest):
    aliases = {}
    for tid, team in manifest.items():
        for name in [team.get('team', ''), team.get('stats_name', ''), *team.get('aliases', [])]:
            if name:
                aliases.setdefault(normalize(name), set()).add(tid)
    return aliases


def _identify_side(side, aliases):
    if side.get('school_id'):
        return side['school_id']
    ids = aliases.get(normalize(side.get('name') or ''), set())
    return next(iter(ids)) if len(ids) == 1 else None


def build_game_logs(season, division, data_dir=None, teams_file=None, metadata=None):
    """Build WBB-compatible rows from an indexed or raw Sidearm/WMT archive.

    Team identity comes from NCAA IDs or exact normalized directory aliases;
    ambiguous identities are reported rather than guessed. Duplicate downloads
    of a shared game are collapsed, preferring the more complete box score.
    """
    validate_season(season)
    if division not in DIVISION_KEYS:
        raise ValueError(f'Invalid division: {division}')
    data_dir = Path(resolve_game_data_dir(data_dir))
    if not data_dir.is_dir():
        raise FileNotFoundError(f'Game directory not found: {data_dir}')
    index_file = data_dir / 'index/seasons' / season / DIVISION_KEYS[division][0]
    if index_file.exists():
        return _build_indexed_game_logs(season, division, data_dir, teams_file, metadata)
    manifest = load_manifest(data_dir, teams_file, season)
    metadata = metadata or game_metadata.load_metadata(season, manifest)
    division_ids = {tid for tid,t in manifest.items() if t.get('division') == division}
    aliases = _name_index(manifest)
    window_start,window_end = _season_window(season)
    files = sorted(data_dir.glob(f'*-*/{season}/*.json'))
    if not files:
        raise FileNotFoundError(f'No Sidearm/WMT game JSON for {season} under {data_dir}')
    games = {}
    counters = dict(files_unreadable=0, files_unsupported=0, games_incomplete=0,
                    entries_outside_season_window=0, games_unidentified=0, duplicates=0)
    for path in files:
        try:
            with path.open() as f:
                data = json.load(f)
            parsed = _parse_game_json(data)
        except (OSError, ValueError, TypeError, AttributeError):
            counters['files_unreadable'] += 1
            continue
        if parsed is None:
            counters['files_unsupported'] += 1
            continue
        game_meta = data.get('Game', {})
        if game_meta.get('PeriodsRegulation', 2) != 2 or game_meta.get('Type', 'BasketballGame') != 'BasketballGame':
            counters['files_unsupported'] += 1
            continue
        date = _game_date(data)
        if not window_start <= date <= window_end:
            counters['entries_outside_season_window'] += 1
            continue
        if data.get('Game', {}).get('IsComplete') is False:
            counters['games_incomplete'] += 1
            continue
        if data.get('data', {}).get('stats_finalized') is False:
            counters['games_incomplete'] += 1
            continue
        home,visitor = parsed['home'],parsed['visitor']
        home_id,visitor_id = _identify_side(home,aliases),_identify_side(visitor,aliases)
        if home.get('score') is None or visitor.get('score') is None:
            counters['games_incomplete'] += 1
            continue
        if home_id not in division_ids and visitor_id not in division_ids:
            counters['games_unidentified'] += 1
            continue
        # Explicit feed IDs can name schools absent from the directory.
        for tid, side in [(home_id,home),(visitor_id,visitor)]:
            if tid is not None and tid not in manifest:
                manifest[tid] = {'ncaa_id':tid,'team':side.get('name') or '', 'conference':''}
        meta = game_metadata.merge(metadata.lookup(date,home_id,visitor_id,path),
                                   game_metadata.from_raw(data,path.resolve().as_uri()))
        entry = {'_metadata':meta,'id':path.stem,'d8':date,'h':home_id,'v':visitor_id,
                 'hs':home['score'],'vs':visitor['score'],'hn':home.get('name'),
                 'vn':visitor.get('name'),'src':str(path.relative_to(data_dir)),
                 'url':path.resolve().as_uri()}
        identities = sorted([(str(home_id) if home_id is not None else normalize(home.get('name') or ''), home['score']),
                             (str(visitor_id) if visitor_id is not None else normalize(visitor.get('name') or ''), visitor['score'])])
        key = (date,tuple(identities))
        quality = sum(v is not None for side in parsed.values() for v in side['stats'].values())
        if key in games:
            counters['duplicates'] += 1
            merged = game_metadata.merge(games[key][0].get('_metadata',{}),meta)
            if quality <= games[key][2]:
                games[key][0]['_metadata'] = merged
                continue
            entry['_metadata'] = merged
        games[key] = (entry,parsed,quality)
    team_games = {}
    for entry,parsed,_quality in games.values():
        for tid in (entry['h'],entry['v']):
            if tid in division_ids:
                team_games.setdefault(tid,[]).append((entry,parsed))
    rows = []
    without_box = 0
    for tid in sorted(team_games,key=lambda tid:manifest[tid]['team'].lower()):
        entries = sorted(team_games[tid],key=lambda pair:(pair[0]['d8'],pair[0]['id']))
        for number,(entry,parsed) in enumerate(entries,1):
            if any(all(v is None for v in side['stats'].values()) for side in parsed.values()):
                without_box += 1
            rows.append(_row(entry,tid,parsed,manifest,season,number,
                             entry['h'],entry['v'],'home','visitor'))
    return rows,dict(season=season,division=division,teams=len(team_games),
        indexed_games=len(games),rows=len(rows),rows_without_box_score=without_box,
        files_scanned=len(files),data_dir=data_dir,**_metadata_counts(rows),**counters)


def _metadata_counts(rows):
    return dict(exhibition_rows=sum(r['GameType']=='EXH' for r in rows),
                neutral_rows=sum(r['HomeAway']=='N' for r in rows),
                rows_unknown_game_type=sum(r['GameType']=='UNKNOWN' for r in rows),
                rows_unknown_venue=sum(r['HomeAway']=='?' for r in rows))
