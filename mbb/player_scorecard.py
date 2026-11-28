"""Player attribution from the exact local games included in a team scorecard.

No play-by-play attribution, on/off inference, or network access. Sidearm's
rounded minutes are retained; WMT's seconds are converted to minutes.
"""
from collections import defaultdict
import csv
import json
import math
from pathlib import Path
import re
from urllib.parse import unquote, urlparse

from mbb import logs
from mbb.config import OUTPUT_DIR
from mbb.membership import normalize

COUNTS = ('fg', 'fga', 'three_made', 'three_attempted', 'turnovers', 'fouls')
SHOOTING = COUNTS[:4]
TEAM_KEYS = dict(zip(COUNTS, ('TeamFG', 'TeamFGA', 'Team3P', 'Team3PA',
                              'TeamTurnovers', 'TeamPersonalFouls')))


def number(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = float(value)
        return result if math.isfinite(result) and result >= 0 else None
    except (ValueError, TypeError):
        return None


def minutes(value):
    if isinstance(value, str) and ':' in value:
        try:
            m, s = value.split(':')
            return int(m) + int(s)/60 if int(m) >= 0 and 0 <= int(s) < 60 else None
        except ValueError:
            return None
    return number(value)


def jersey(value):
    value = '' if value is None else str(value).strip()
    # Keep 0 and 00 distinct. Other two-digit numbers may be zero-padded.
    return str(int(value)) if value.isdigit() and int(value) else value


def roster_names(season, team_id):
    path = OUTPUT_DIR / f'rosters_{season}.csv'
    names = defaultdict(set)
    if path.exists():
        with path.open() as file:
            for r in csv.DictReader(file):
                if str(r.get('team_id')) == str(team_id) and r.get('season') == season:
                    names[jersey(r.get('jersey'))].add(r['name'])
    return {k: next(iter(v)) for k, v in names.items() if k and len(v) == 1}


def canonical_name(player, names):
    """Expand feed names only when jersey and a meaningful surname agree."""
    candidate = names.get(player['jersey'])
    tokens = lambda n: [normalize(t) for t in re.findall(r'[^\W\d_]+', n)]
    surname = {t for t in tokens(candidate)[1:] if len(t)>2 and t not in {'iii', 'junior'}} if candidate else set()
    return candidate if candidate and surname & set(tokens(player['name'])) else player['name']


def parse_sidearm(data, side):
    block = data.get('Stats', {}).get(side) or {}
    identities = defaultdict(set)
    for p in block.get('Players') or []:
        name = ' '.join(filter(None, [p.get('FirstName'), p.get('LastName')])).strip()
        if name:
            identities[jersey(p.get('UniformNumber'))].add(name)
    rows = (block.get('PlayerGroups', {}).get('Players') or {}).get('Values') or []
    result = []
    for p in rows:
        uni = jersey(p.get('Uni'))
        name = p.get('Name') or ''
        if not name or normalize(name) in {'team', 'totals', 'total'}:
            continue
        names = identities.get(uni, set())
        name = next(iter(names)) if len(names) == 1 else name
        fg, fga = logs._split_range(p.get('Fgam'))
        th, tha = logs._split_range(p.get('Tpam'))
        if minutes(p.get('Minutes')) is None and all(number(p.get(k)) is None for k in ('Turnovers', 'PersonalFouls')) and fg is None:
            continue  # DNP/blank roster rows are not appearances.
        result.append(dict(jersey=uni, name=name, minutes=minutes(p.get('Minutes')),
            fg=fg, fga=fga, three_made=th, three_attempted=tha,
            turnovers=number(p.get('Turnovers')), fouls=number(p.get('PersonalFouls'))))
    return result


def parse_wmt(data, team_id):
    """Use period zero only, never add period rows to game totals.

    WMT encodes zero counting stats sparsely. Mark omitted values as candidates
    for zero; the caller accepts them only if that entire metric reconciles
    exactly with the independently parsed team box score.
    """
    comps = [c for c in data.get('competitors', []) if str(c.get('schoolId')) == str(team_id)]
    if len(comps) != 1:
        return []
    players = data.get('players') or {}
    players = players.get('data', []) if isinstance(players, dict) else []
    keys = dict(zip(COUNTS, ('sFieldGoalsMade', 'sFieldGoalsAttempted',
        'sThreePointFieldGoalsMade', 'sThreePointFieldGoalsAttempted', 'sTurnovers', 'sPersonalFouls')))
    result = []
    for p in players:
        if str(p.get('team_id')) != str(comps[0]['teamId']):
            continue
        totals = [s.get('statistic') for s in p.get('statistic', []) if s.get('period') == 0]
        if len(totals) != 1 or not isinstance(totals[0], dict) or not totals[0]:
            continue
        stats = totals[0]
        if not p.get('games_played') and not stats.get('sGames'):
            continue
        row = dict(jersey=jersey(p.get('xml_uni')), name=p.get('xml_name') or p.get('ncaa_xml_name') or '',
                   minutes=number(stats.get('sMinutesPlayed', stats.get('cMinutesPerGame'))), _sparse=[])
        if row['minutes'] is not None:
            row['minutes'] /= 60
        for field, key in keys.items():
            row[field] = number(stats.get(key))
            if key not in stats:
                alternate = {'turnovers': 'cTurnoversPerGame', 'fouls': 'cTotalFouls'}.get(field)
                row[field] = number(stats.get(alternate)) if alternate else None
                if row[field] is None:
                    row[field] = 0
                    row['_sparse'].append(field)
        if row['name']:
            result.append(row)
    return result


def extract(data, team_id, manifest):
    if not isinstance(data, dict):
        return []
    if isinstance(data.get('Game'), dict):
        aliases = logs._name_index(manifest)
        parsed = logs._parse_game_json(data) or {}
        sides = [key for key, side in [('HomeTeam', 'home'), ('VisitingTeam', 'visitor')]
                 if logs._identify_side(parsed.get(side, {}), aliases) == team_id]
        return parse_sidearm(data, sides[0]) if len(sides) == 1 else []
    if isinstance(data.get('data'), dict):
        return parse_wmt(data['data'], team_id)
    return []


def divide(a, b):
    return a/b if b else None


def aggregate(games, checks, split):
    chosen = [g for g in games if split == 'all' or g['result'] == ('W' if split == 'wins' else 'L')]
    team = [g for g in checks if split == 'all' or g['result'] == ('W' if split == 'wins' else 'L')]
    groups = defaultdict(list)
    for g in chosen:
        groups[g['player_id']].append(g)
    out = []
    for player_id, rows in groups.items():
        def total(key):
            values = [r[key] for r in rows if r[key] is not None]
            return sum(values) if values else None
        p = dict(split=split, player_id=player_id, name=rows[0]['name'], jersey=rows[0]['jersey'],
                 games=len(rows), minutes=total('minutes'),
                 shooting_games=sum(r['two_attempted'] is not None for r in rows),
                 three_shooting_games=sum(r['three_attempted'] is not None for r in rows),
                 turnover_games=sum(r['turnovers'] is not None for r in rows),
                 foul_games=sum(r['fouls'] is not None for r in rows),
                 minutes_games=sum(r['minutes'] is not None for r in rows))
        for key in ('two_made', 'two_attempted', 'two_missed', 'three_made', 'three_attempted', 'three_missed', 'turnovers', 'fouls'):
            p[key] = total(key)
        p['two_pct'] = divide(p['two_made'], p['two_attempted']) if p['two_made'] is not None else None
        p['three_pct'] = divide(p['three_made'], p['three_attempted']) if p['three_made'] is not None else None
        for field, denom in [('two_attempted', 'team_two_attempted'), ('two_missed', 'team_two_missed'),
                             ('three_made', 'team_three_made'), ('three_attempted', 'team_three_attempted'), ('three_missed', 'team_three_missed'),
                             ('turnovers', 'team_turnovers'), ('fouls', 'team_fouls')]:
            values = [c[denom] for c in team]
            p[field+'_share'] = divide(p[field], sum(values)) if p[field] is not None and all(v is not None for v in values) else None
        for field in ('turnovers', 'fouls'):
            paired = [r for r in rows if r[field] is not None and r['minutes'] is not None]
            p[field+'_rate_minutes'] = sum(r['minutes'] for r in paired)
            p[field+'_per40'] = divide(40*sum(r[field] for r in paired), p[field+'_rate_minutes'])
        p['four_foul_games'] = sum(r['fouls'] is not None and r['fouls'] >= 4 for r in rows)
        out.append(p)
    return sorted(out, key=lambda p: (-(p['two_attempted'] or 0), p['name']))


def build_player_report(rows, manifest, target_id, season, name_map=None):
    names = roster_names(season, target_id) if name_map is None else name_map
    games, checks, warnings = [], [], []
    for number_, row in enumerate(rows, 1):
        common = dict(game=number_, date=row['Date'], opponent=row['Opponent'], result=row['W_L'], raw_file=row['URL'])
        check = dict(common, player_rows=0, team_two_made=row['TeamFG']-row['Team3P'],
            team_two_attempted=row['TeamFGA']-row['Team3PA'],
            team_two_missed=row['TeamFGA']-row['Team3PA']-row['TeamFG']+row['Team3P'],
            team_three_made=row['Team3P'], team_three_attempted=row['Team3PA'],
            team_three_missed=row['Team3PA']-row['Team3P'],
            team_turnovers=row['TeamTurnovers'], team_fouls=row.get('TeamPersonalFouls'))
        try:
            url = urlparse(row['URL'])
            if url.scheme != 'file' or url.netloc not in ('', 'localhost'):
                raise ValueError('player source is not a local file')
            data = json.loads(Path(unquote(url.path)).read_text())
            players = extract(data, target_id, manifest)
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            players = []
            warnings.append(f"{row['Date']} {row['Opponent']}: player data unavailable ({exc})")
        # Sparse WMT zeros are accepted only when the complete metric reconciles.
        for field in COUNTS:
            vals = [p[field] for p in players]
            reconciled = bool(vals) and all(v is not None for v in vals) and sum(vals) == row.get(TEAM_KEYS[field])
            if not reconciled:
                for p in players:
                    if field in p.get('_sparse', []):
                        p[field] = None
        seen = set()
        for p in players:
            for field in COUNTS:
                value = number(p[field])
                p[field] = int(value) if value is not None and value.is_integer() else None
            if all(p[k] is not None for k in SHOOTING):
                fg, fga, th, tha = [p[k] for k in SHOOTING]
                if not (th <= fg <= fga and th <= tha <= fga and fg-th <= fga-tha):
                    for k in SHOOTING:
                        p[k] = None
            # Pair makes with attempts so missing games cannot distort pooled 3P%.
            if p['three_made'] is None or p['three_attempted'] is None or p['three_made']>p['three_attempted']:
                p['three_made']=p['three_attempted']=None
            p['name'] = canonical_name(p, names)
            p['player_id'] = f"{target_id}:{p['jersey']}:{normalize(p['name'])}"
            if p['player_id'] in seen:
                warnings.append(f"{row['Date']} {row['Opponent']}: duplicate player row omitted: {p['name']}")
                continue
            seen.add(p['player_id'])
            p.pop('_sparse', None)
            ready = all(p[k] is not None for k in SHOOTING)
            p['two_made'] = p['fg']-p['three_made'] if ready else None
            p['two_attempted'] = p['fga']-p['three_attempted'] if ready else None
            p['two_missed'] = p['two_attempted']-p['two_made'] if ready else None
            p['two_pct'] = divide(p['two_made'], p['two_attempted']) if ready else None
            p['three_missed'] = p['three_attempted']-p['three_made'] if p['three_attempted'] is not None else None
            p['three_pct'] = divide(p['three_made'], p['three_attempted']) if p['three_attempted'] is not None else None
            games.append(dict(common, **p))
        current = [p for p in games if p['game'] == number_]
        check['player_rows'] = len(current)
        for field in ('two_made', 'two_attempted', 'two_missed', 'three_made', 'three_attempted', 'three_missed', 'turnovers', 'fouls'):
            vals = [p[field] for p in current]
            total = sum(v for v in vals if v is not None) if vals else None
            team_total = check['team_'+field]
            check['player_'+field] = total
            check[field+'_gap'] = team_total-total if total is not None and team_total is not None else None
            check[field+'_complete'] = bool(vals) and all(v is not None for v in vals) and total == team_total
        if not current:
            warnings.append(f"{row['Date']} {row['Opponent']}: no usable player box-score rows")
        checks.append(check)
    return dict(included_games=len(rows), games_with_players=sum(bool(c['player_rows']) for c in checks),
        splits={s: aggregate(games, checks, s) for s in ('all', 'losses', 'wins')},
        games=games, reconciliation=checks, warnings=warnings,
        notes=[
            'Only the same regular-season DI games and cutoff as the team scorecard are included. Unlisted players are not assumed to have played.',
            'Two-point makes/attempts subtract threes from field goals; two- and three-point percentages use pooled counts. Shares use team totals for the selected split, including unattributed events. Missing makes/attempts are excluded as pairs, and zero attempts yield no shooting percentage.',
            'Turnovers and personal fouls per 40 use only player-game rows with both the event count and minutes. Sidearm minutes are rounded; small samples can produce extreme rates. These are not usage-adjusted rates.',
            'Personal fouls cannot identify who allowed free throws, shooting versus offensive or intentional fouls, defensive matchup responsibility, or lineup effects. Technical fouls are not added to personal fouls.',
            'A positive reconciliation gap is a team or unassigned event, missing player data, or a source discrepancy; a negative gap means player totals exceed team totals. No gap is assigned to a player. Missing counts remain unknown. WMT omitted zero counts are accepted only when the complete metric reconciles with team totals.',
        ])
