"""Within-season rotation continuity from reconciled player minute shares.

This measures changes in playing-time allocation, not actual five-player
combinations. It requires no guesses about starter order or substitutions.
"""
from collections import defaultdict
import csv
import json
from pathlib import Path
from statistics import mean
from urllib.parse import unquote, urlparse

from mbb import player_scorecard as players
from mbb.membership import normalize


def roster_index(season):
    path = players.OUTPUT_DIR / f'rosters_{season}.csv'
    names = defaultdict(lambda: defaultdict(set))
    if path.exists():
        with path.open() as file:
            for row in csv.DictReader(file):
                tid = row.get('team_id', '')
                if tid.isdigit() and row.get('season') == season:
                    names[int(tid)][players.jersey(row.get('jersey'))].add(row['name'])
    return {tid: {uni: next(iter(values)) for uni, values in team.items() if uni and len(values)==1}
            for tid, team in names.items()}


def minute_shares(data, row, manifest, names):
    """Reject partial minutes, duplicate identities and implausible totals.

    Sidearm reports rounded whole minutes, so total rounding tolerance is half
    a minute per listed player. WMT seconds allow a 0.1 minute tolerance.
    """
    try:
        records = players.extract(data, row['_team_id'], manifest)
        duration = row.get('_minutes', 40)
        if not records:
            return None, 'no player minutes'
        sidearm = 'Game' in data
        shares = {}
        jerseys = set()
        for p in records:
            value = players.number(p['minutes'])
            if value is None or value > duration + (.5 if sidearm else 1/60):
                return None, 'missing or invalid player minutes'
            name = players.canonical_name(p, names)
            # Surname/first initial tolerates full versus abbreviated feed names.
            # Require unique jerseys within each game; never merge two rows.
            if not p['jersey'] or p['jersey'] in jerseys:
                return None, 'missing or duplicate player jersey'
            jerseys.add(p['jersey'])
            tokens = name.replace(',', ' ').split()
            suffixes = {'jr', 'sr', 'ii', 'iii', 'iv'}
            tokens = [t for t in tokens if normalize(t) not in suffixes]
            identity = f"{p['jersey']}:{normalize(tokens[0])[:1]}:{normalize(tokens[-1])}" if tokens else ''
            if not identity or identity in shares:
                return None, 'ambiguous player identity'
            shares[identity] = dict(name=name, minutes=value)
        total = sum(p['minutes'] for p in shares.values())
        tolerance = len(records)*.5+.01 if sidearm else .1
        if not total or abs(total-5*duration) > tolerance:
            return None, 'player minutes do not reconcile with game duration'
        for p in shares.values():
            p['share'] = p['minutes']/total
        return shares, ''
    except (AttributeError, TypeError, ValueError, KeyError, IndexError):
        return None, 'unsupported or malformed player minutes'


def overlap(previous, current):
    """One minus total variation distance of player minute distributions."""
    return sum(min(previous.get(i, {}).get('share', 0), current.get(i, {}).get('share', 0))
               for i in previous.keys() | current.keys())


def summarize(team_id, states, known, manifest, coverage, min_games, min_coverage, excluded_game_keys=()):
    keys = sorted(set(known) | set(states))
    pairs = []; excluded_pairs = 0
    def opponent(key):
        ids=[int(i) for i in key.split('|')[1:] if i.isdigit() and int(i)!=team_id]
        return manifest.get(ids[0],{}).get('team','') if len(ids)==1 else ''
    for previous, current in zip(keys, keys[1:]):
        if previous in excluded_game_keys or current in excluded_game_keys:
            excluded_pairs += 1
            continue
        a = states.get(previous, {})
        b = states.get(current, {})
        pair = dict(previous_date=previous.split('|')[0], date=current.split('|')[0],
                    previous_game_key=previous, game_key=current,
                    previous_opponent=a.get('opponent', opponent(previous)), opponent=b.get('opponent', opponent(current)),
                    previous_raw_file=a.get('raw_file', ''), raw_file=b.get('raw_file', ''),
                    continuity=None, reason='', biggest_changes=[])
        if a.get('shares') is None or b.get('shares') is None:
            pair['reason'] = '; '.join(sorted({s.get('reason', 'missing known game') for s in (a,b) if s.get('shares') is None}))
        else:
            x, y = a['shares'], b['shares']
            pair['continuity'] = min(1.0, max(0.0, overlap(x, y)))
            changes = []
            for identity in x.keys() | y.keys():
                before, after = x.get(identity, {}), y.get(identity, {})
                changes.append(dict(player_id=identity, name=after.get('name') or before['name'],
                    previous_minutes=before.get('minutes', 0), minutes=after.get('minutes', 0),
                    previous_share=before.get('share', 0), share=after.get('share', 0),
                    share_change=after.get('share', 0)-before.get('share', 0)))
            pair['biggest_changes'] = sorted(changes, key=lambda p: (-abs(p['share_change']), p['name']))[:3]
        pairs.append(pair)
    usable = [p['continuity'] for p in pairs if p['continuity'] is not None]
    usable_games = sum(s['shares'] is not None for s in states.values())
    pair_coverage = len(usable)/len(pairs) if pairs else None
    reasons = []
    if not coverage['eligible']:
        reasons.append('fails team scorecard coverage/sample/venue rules')
    if usable_games < max(2, min_games):
        reasons.append(f'fewer than {max(2,min_games)} complete minute games')
    if len(usable) < max(1, min_games-1):
        reasons.append(f'fewer than {max(1,min_games-1)} usable adjacent pairs')
    if pair_coverage is None or pair_coverage < min_coverage:
        reasons.append('insufficient coverage of adjacent known DI game pairs')
    return dict(team_id=team_id, team=manifest[team_id]['team'], conference=manifest[team_id].get('conference', ''),
                included_games=len(states), complete_minute_games=usable_games, known_games=len(set(keys)-set(excluded_game_keys)),
                analysis_excluded_pairs=excluded_pairs,
                usable_pairs=len(usable), known_pairs=len(pairs), pair_coverage=pair_coverage,
                continuity=mean(usable) if usable else None, eligible=not reasons,
                reason='; '.join(reasons)), pairs


def build_report(rows, manifest, season, target_id, expected, coverage, similar, min_games, min_coverage, excluded_game_keys=()):
    # Load each deduplicated source once, even when both teams enter the analysis.
    by_source = defaultdict(list)
    for row in rows:
        by_source[row['URL']].append(row)
    states = defaultdict(dict)
    names = roster_index(season)
    for source, game_rows in by_source.items():
        try:
            url = urlparse(source)
            if url.scheme != 'file' or url.netloc not in ('', 'localhost'):
                raise ValueError('not a local source')
            data = json.loads(Path(unquote(url.path)).read_text())
        except (OSError, ValueError, TypeError):
            data = {}
        for row in game_rows:
            tid = row['_team_id']
            shares, reason = minute_shares(data, row, manifest, names.get(tid, {}))
            states[tid][row['_game_key']] = dict(shares=shares, reason=reason,
                opponent=row['Opponent'], raw_file=source)
    teams = []; target_pairs = []
    for tid in sorted(coverage, key=lambda i: manifest[i]['team']):
        summary, pairs = summarize(tid, states[tid], expected.get(tid, set()), manifest,
                                   coverage[tid], min_games, min_coverage, excluded_game_keys)
        teams.append(summary)
        if tid == target_id:
            target_pairs = pairs
    target = next(t for t in teams if t['team_id'] == target_id)
    pool = [t for t in teams if t['eligible'] and t['continuity'] is not None]
    peers = [t for t in pool if t['team_id'] != target_id]
    cohorts = dict(division_i=peers, conference=[t for t in peers if t['conference']==target['conference']],
                   similar_schedule=[t for t in peers if t['team_id'] in similar])
    comparisons = []
    for key, group in cohorts.items():
        comparisons.append(dict(cohort=key, teams=len(group),
            mean_continuity=mean(t['continuity'] for t in group) if group else None))
    rank = percentile = None
    if target['eligible'] and pool:
        value = target['continuity']
        rank = 1+sum(t['continuity'] > value+1e-12 for t in pool)
        percentile = 100*(sum(t['continuity'] < value-1e-12 for t in pool)+
                          .5*sum(abs(t['continuity']-value)<=1e-12 for t in pool))/len(pool)
    return dict(metric='rotation_continuity', target=target, comparisons=comparisons,
                rank=rank, rank_teams=len(pool), stability_percentile=percentile,
                teams=teams, games=target_pairs,
                minimum_games=max(2,min_games), minimum_pairs=max(1,min_games-1), minimum_pair_coverage=min_coverage,
                notes=[
                    'Rotation continuity is the mean overlap in player minute shares between adjacent known regular-season DI games: sum of min(previous share, current share) across players. Each game is normalized by total player minutes, including overtime; each usable pair has equal weight.',
                    '100% means identical playing-time allocation; 0% means no overlap. For example, moving 10 of 200 player-minutes from one player to another produces 95% overlap. Higher means more stable, not necessarily better.',
                    'This is a within-season rotation proxy, not five-player lineup continuity, starter continuity, or returning minutes from last season. Box scores cannot show which five players shared the court or explain injuries, coaching decisions, fouls, or game situations.',
                    'Player identities use jersey plus name, expanded against the local season roster where possible. Changes in feed names or jersey assignments can affect matching. Duplicate or missing jerseys make a game unusable.',
                    'Minute totals must reconcile to five times game duration, allowing half a minute of rounding per Sidearm player or 0.1 minute for WMT seconds. Missing minutes are not filled with zero; an absent player in an otherwise complete box score has zero share.',
                    'Missing or unusable known games break the sequence; pairs are never bridged across them. The sequence includes known completed regular DI games through the same cutoff, so unlisted missing games can still escape detection.',
                    'Pairs adjacent to an intentionally excluded game are omitted from both the calculation and pair-coverage denominator. Exclusions never create a new adjacency between the games on either side.',
                    f'Comparison teams must satisfy the team scorecard rules, have at least {max(2,min_games)} complete minute games, {max(1,min_games-1)} usable pairs, and {min_coverage:.0%} coverage of adjacent known game pairs. Peer means weight teams equally and exclude the target. Rank 1 is most stable; ranks cover only eligible downloaded teams.',
                ])
