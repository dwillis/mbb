"""National player shooting exports from classified local Division I games."""
from collections import defaultdict

from mbb import player_scorecard, scorecard
from mbb.lineup_scorecard import roster_index

SORT_FIELDS=('three_attempted_share','three_attempted','three_pct','three_made')
FIELDS=('season','as_of','team_id','team','conference','player_id','name','jersey','split',
        'games','minutes','three_shooting_games','three_made','three_attempted','three_missed','three_pct',
        'three_attempted_share','three_made_share','three_missed_share','team_games','team_three_made',
        'team_three_attempted','team_season_games','team_known_games','team_coverage',
        'team_player_data_games','team_three_reconciled_games','team_three_point_data_coverage','team_three_point_complete')


def build_report(rows,manifest,meta,season,as_of,min_three_attempts=10,split='all',
                 team_ids=None,min_coverage=0,require_complete_threes=False,sort='three_attempted_share',on_team=None):
    if min_three_attempts<0:
        raise ValueError('Minimum three-point attempts must be nonnegative')
    if not 0<=min_coverage<=1:
        raise ValueError('Minimum coverage must be between 0 and 1')
    if split not in ('all','wins','losses') or sort not in SORT_FIELDS:
        raise ValueError('Unknown player split or sort field')
    division_ids={tid for tid,t in manifest.items() if t.get('division')=='I'}
    selected=division_ids if team_ids is None else set(team_ids)
    if not selected or not selected<=division_ids:
        raise ValueError('Players requires confirmed Division I teams for the requested season')
    valid,excluded=scorecard.select_games(rows,manifest,as_of)
    grouped=defaultdict(list)
    for row in valid:
        if row['_team_id'] in selected:grouped[row['_team_id']].append(row)
    expected=meta.expected(as_of,division_ids)
    names=roster_index(season)
    output=[];coverage=[];warnings=[];eligible_players=0
    for tid in sorted(selected,key=lambda i:manifest[i]['team']):
        team=manifest[tid]
        games=sorted(grouped[tid],key=lambda r:(r['Date'],r['_game_key']))
        data=player_scorecard.build_player_report(games,manifest,tid,season,name_map=names.get(tid,{}))
        checks=[c for c in data['reconciliation'] if split=='all' or c['result']==('W' if split=='wins' else 'L')]
        known=expected.get(tid,set())|{g['_game_key'] for g in games}
        season_coverage=len(games)/len(known) if known else None
        player_games=sum(bool(c['player_rows']) for c in checks)
        reconciled=sum(c['three_made_complete'] and c['three_attempted_complete'] for c in checks)
        complete=bool(checks) and reconciled==len(checks)
        denominators=dict(team_games=len(checks),team_three_made=sum(c['team_three_made'] for c in checks),
            team_three_attempted=sum(c['team_three_attempted'] for c in checks),
            team_season_games=len(games),team_known_games=len(known),team_coverage=season_coverage,
            team_player_data_games=player_games,team_three_reconciled_games=reconciled,
            team_three_point_data_coverage=reconciled/len(checks) if checks else None,
            team_three_point_complete=complete)
        reasons=[]
        if season_coverage is None or season_coverage<min_coverage:reasons.append('insufficient known-schedule coverage')
        if require_complete_threes and not complete:reasons.append('incomplete player three-point totals')
        if not checks:reasons.append('no usable games in selected split')
        players=data['splits'][split]
        qualified=[p for p in players if p['three_attempted'] is not None and p['three_attempted']>=min_three_attempts]
        eligible_players+=len(players)
        for p in qualified if not reasons else []:
            output.append(dict(season=season,as_of=as_of,team_id=tid,team=team['team'],
                               conference=team.get('conference',''),**p,**denominators))
        coverage.append(dict(team_id=tid,team=team['team'],conference=team.get('conference',''),
            **denominators,players_with_data=len(players),players_meeting_attempt_threshold=len(qualified),
            exported_players=len(qualified) if not reasons else 0,passes_coverage_filters=not reasons,reason='; '.join(reasons)))
        warnings.extend(dict(team_id=tid,team=team['team'],message=w) for w in data['warnings'])
        if on_team:on_team(len(coverage),len(selected),team['team'])
    output.sort(key=lambda p:(p[sort] is None,-(p[sort] or 0),-p['three_attempted'],p['team'],p['name']))
    return dict(season=season,as_of=as_of,split=split,min_three_attempts=min_three_attempts,
        min_coverage=min_coverage,require_complete_threes=require_complete_threes,sort=sort,
        division_i_teams=len(division_ids),selected_teams=len(selected),
        teams_with_games=sum(bool(c['team_games']) for c in coverage),
        teams_with_complete_threes=sum(c['team_three_point_complete'] for c in coverage),
        players_with_data=eligible_players,qualifying_players=len(output),players=output,coverage=coverage,
        excluded_games=[g for g in excluded if g['team_id'] in selected],warnings=warnings,
        notes=[
            'Includes confirmed regular-season DI-vs-DI games with consistent team box scores through the cutoff. Exhibitions, unknown classifications, and non-DI opponents are excluded, as in the team scorecard. No scorecard-specific opponent exclusions are inherited.',
            'three_attempted_share = player 3PA / team 3PA across every included team game in the selected split, including games in which the player did not appear. The attempt threshold is applied after computing all team denominators. A threshold of 10 includes exactly 10 attempts.',
            'Counts and percentages are descriptive, unadjusted statistics from the downloaded Sidearm/WMT archive. Shares and shooting percentages are fractions in CSV/JSON. Player rows are grouped by team and feed/roster identity, not merged across teams.',
            'Missing player data are not filled with zero. Team denominators retain all usable team games, so missing player counts can understate a player\'s share. team_three_point_complete requires player makes AND attempts to reconcile for every included team game; use --require-complete-threes to restrict to these teams.',
            'team_coverage compares all usable regular DI games with the known completed DI schedule before the wins/losses split. It is a lower-bound archive-completeness check; unlisted missing games cannot be detected. --min-coverage filters teams by this coverage, not by player playing time.',
            'All teams with usable data are included by default, without the team scorecard\'s five-game eligibility requirement. Sorting is not a complete official national ranking. Coverage includes every selected DI team, even when it has no qualifying players.',
        ])


def write_report(report,path):
    """Write the player CSV plus coverage and full-data sidecars."""
    import csv
    import json
    from pathlib import Path
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('w',newline='') as file:
        writer=csv.DictWriter(file,FIELDS,extrasaction='ignore')
        writer.writeheader();writer.writerows(report['players'])
    scorecard.write_csv(path.with_suffix('.coverage.csv'),report['coverage'])
    path.with_suffix('.report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False)+'\n')
    return path
