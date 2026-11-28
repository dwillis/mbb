import copy
import json

import pytest

from mbb import player_scorecard as ps


MANIFEST = {392: {'team': 'Maryland'}, 1: {'team': 'Opponent'}}


def sidearm_player(**changes):
    p = dict(Uni='01', Name='P. SHOOTER', Minutes='20', Fgam='6-10', Tpam='2-4',
             Turnovers='2', PersonalFouls='3')
    p.update(changes)
    return p


def payload(players=None):
    return {'Game': {'HomeTeam': {'Name': 'Opponent', 'Score': 80},
                     'VisitingTeam': {'Name': 'Maryland', 'Score': 70}},
            'Stats': {'VisitingTeam': {
                'Players': [{'FirstName': 'Pat', 'LastName': 'Shooter', 'UniformNumber': '01'}],
                'PlayerGroups': {'Players': {'Values': players if players is not None else [sidearm_player()]}}}}}


def game(tmp_path, data=None, **changes):
    path = tmp_path / f"{len(list(tmp_path.glob('*.json')))}.json"
    path.write_text(json.dumps(payload() if data is None else data))
    r = dict(Date='2026-11-10', Opponent='Opponent', W_L='L', URL=path.as_uri(),
             TeamFG=6, TeamFGA=10, Team3P=2, Team3PA=4, TeamTurnovers=3, TeamPersonalFouls=3)
    r.update(changes)
    return r


def build(rows):
    # Avoid coupling fixture identities to the working roster archive.
    return ps.build_player_report(rows, MANIFEST, 392, '2000-01')


def test_sidearm_visitor_identity_counts_rates_and_unassigned_turnover(tmp_path):
    report = build([game(tmp_path)])
    p = report['splits']['losses'][0]
    assert p['name'] == 'Pat Shooter' and p['jersey'] == '1'
    assert (p['two_made'], p['two_attempted'], p['two_missed']) == (4, 6, 2)
    assert p['two_pct'] == pytest.approx(4/6)
    assert p['turnovers_per40'] == 4 and p['fouls_per40'] == 6
    assert p['turnovers_share'] == pytest.approx(2/3)
    assert report['reconciliation'][0]['turnovers_gap'] == 1
    assert not report['reconciliation'][0]['turnovers_complete']
    assert report['reconciliation'][0]['two_attempted_complete']
    assert len(report['games']) == 1  # Identity list is not another stat row.


def test_weighted_splits_and_per40_exclude_missing_minutes(tmp_path):
    a = game(tmp_path)
    b = game(tmp_path, payload([sidearm_player(Fgam='1-1', Tpam='0-0', Minutes='DNP', Turnovers='4')]),
             TeamFG=1, TeamFGA=1, Team3P=0, Team3PA=0, TeamTurnovers=4, W_L='W')
    report = build([a, b])
    p = report['splits']['all'][0]
    assert p['two_pct'] == pytest.approx(5/7)
    assert p['turnovers'] == 6 and p['turnovers_per40'] == 4
    assert p['minutes_games'] == 1
    assert report['splits']['wins'][0]['turnovers_per40'] is None
    assert report['splits']['losses'][0]['two_pct'] == pytest.approx(4/6)


def test_missing_and_invalid_counts_are_unknown_not_zero(tmp_path):
    report = build([game(tmp_path, payload([sidearm_player(Fgam='1-0', Turnovers='', PersonalFouls='-1', Minutes='0')]))])
    p = report['games'][0]
    assert p['two_attempted'] is None and p['two_pct'] is None
    assert p['turnovers'] is None and p['fouls'] is None
    assert report['splits']['all'][0]['turnover_games'] == 0
    assert report['splits']['all'][0]['turnovers_per40'] is None


def test_duplicate_stats_dnp_and_team_rows_are_not_players(tmp_path):
    p = sidearm_player()
    data = payload([p, copy.deepcopy(p), sidearm_player(Name='TEAM', Uni=''),
                    sidearm_player(Name='Did Not Play', Uni='9', Minutes='DNP',
                                    Fgam='', Tpam='', Turnovers='', PersonalFouls='')])
    report = build([game(tmp_path, data)])
    assert len(report['games']) == 1
    assert 'duplicate' in report['warnings'][0]


def wmt(stats, extra=None):
    p = {'team_id': 123, 'xml_name': 'Pat Shooter', 'xml_uni': '1', 'games_played': 1,
         'statistic': [{'period': 0, 'statistic': stats},
                       {'period': 1, 'statistic': {'sFieldGoalsMade': 99}}]}
    return {'data': {'competitors': [{'teamId': 456, 'schoolId': 1}, {'teamId': 123, 'schoolId': 392}],
                     'players': {'data': [p] + (extra or [])}}}


def test_wmt_period_zero_seconds_sparse_zeros_and_team_id(tmp_path):
    stats = dict(sGames=1, sMinutesPlayed=1230, sFieldGoalsMade=4, sFieldGoalsAttempted=6,
                 sTurnovers=2, sPersonalFouls=3)
    opponent = {'team_id': 456, 'xml_name': 'Other Player', 'games_played': 1,
                'statistic': [{'period': 0, 'statistic': stats}]}
    report = build([game(tmp_path, wmt(stats, [opponent]), TeamFG=4, TeamFGA=6, Team3P=0, Team3PA=0)])
    p = report['games'][0]
    assert len(report['games']) == 1
    assert p['minutes'] == 20.5 and p['two_made'] == 4
    assert p['three_made'] == 0 and p['three_attempted'] == 0
    assert p['turnovers'] == 2


def test_wmt_missing_counts_do_not_turn_into_zero_if_not_reconciled(tmp_path):
    report = build([game(tmp_path, wmt(dict(sGames=1, sMinutesPlayed=600)))])
    p = report['games'][0]
    assert p['two_made'] is None and p['turnovers'] is None and p['fouls'] is None
    assert not report['reconciliation'][0]['two_attempted_complete']


def test_wmt_explicit_zero_aliases_allow_unassigned_team_events(tmp_path):
    stats = dict(sGames=1, sMinutesPlayed=600, cTurnoversPerGame=0, cTotalFouls=0)
    p = build([game(tmp_path, wmt(stats))])['games'][0]
    assert p['turnovers'] == 0 and p['fouls'] == 0


def test_missing_source_and_player_block_leave_team_games_visible(tmp_path):
    a = game(tmp_path, {'Game': {}})
    b = dict(a, URL=(tmp_path/'missing.json').as_uri())
    c = dict(a, URL='https://example.com/game.json')
    report = build([a, b, c])
    assert report['included_games'] == 3 and report['games_with_players'] == 0
    assert len(report['reconciliation']) == 3
    assert report['splits']['all'] == []


def test_zero_attempts_zero_minutes_and_mmss(tmp_path):
    r = game(tmp_path, payload([sidearm_player(Minutes='0:30', Fgam='0-0', Tpam='0-0')]),
             TeamFG=0, TeamFGA=0, Team3P=0, Team3PA=0)
    p = build([r])['splits']['all'][0]
    assert p['minutes'] == .5 and p['two_pct'] is None
    assert ps.minutes('1:60') is None
    assert ps.jersey('00') != ps.jersey('0')
    assert ps.jersey(0) == '0'


def test_roster_matching_requires_jersey_and_surname(tmp_path, monkeypatch):
    monkeypatch.setattr(ps, 'roster_names', lambda *a: {'1': 'Patrick Shooter II'})
    assert build([game(tmp_path)])['games'][0]['name'] == 'Patrick Shooter II'
    monkeypatch.setattr(ps, 'roster_names', lambda *a: {'1': 'Pat Different'})
    assert build([game(tmp_path)])['games'][0]['name'] == 'Pat Shooter'


def test_three_point_splits_pool_counts_and_reconcile_team_shares(tmp_path):
    a=game(tmp_path,payload([sidearm_player(),sidearm_player(Uni='2',Name='Other Shooter',
        Fgam='1-3',Tpam='1-3',Turnovers='0',PersonalFouls='0')]),
        TeamFG=7,TeamFGA=13,Team3P=3,Team3PA=7)
    b=game(tmp_path,payload([sidearm_player(Fgam='1-1',Tpam='1-1')]),
        TeamFG=1,TeamFGA=1,Team3P=1,Team3PA=1,W_L='W')
    report=build([a,b]);p=next(p for p in report['splits']['all'] if p['name']=='Pat Shooter')
    assert (p['three_made'],p['three_attempted'],p['three_missed'])==(3,5,2)
    assert p['three_pct']==pytest.approx(.6)  # pooled counts, rather than (.5+1)/2
    assert p['three_made_share']==pytest.approx(3/4)
    assert p['three_attempted_share']==pytest.approx(5/8)
    assert p['three_missed_share']==pytest.approx(2/4)
    assert p['three_shooting_games']==2
    assert report['splits']['wins'][0]['three_pct']==1
    assert next(p for p in report['splits']['losses'] if p['name']=='Pat Shooter')['three_pct']==.5
    assert report['games'][0]['three_pct']==.5 and report['games'][0]['three_missed']==2
    assert all(c['three_made_complete'] and c['three_attempted_complete'] and c['three_missed_complete'] for c in report['reconciliation'])


@pytest.mark.parametrize('tpam',['','0-','2-1'])
def test_missing_or_invalid_three_point_pairs_are_unknown(tmp_path,tpam):
    r=build([game(tmp_path,payload([sidearm_player(Fgam='',Tpam=tpam)]))])
    p=r['splits']['all'][0]
    assert p['three_pct'] is None and p['three_made'] is None
    assert p['three_attempted'] is None and p['three_shooting_games']==0
    assert not r['reconciliation'][0]['three_attempted_complete']


def test_three_point_stats_survive_missing_total_fg_and_zero_attempts_have_no_pct(tmp_path):
    r=build([game(tmp_path,payload([sidearm_player(Fgam='',Tpam='1-3')]))])
    p=r['splits']['all'][0]
    assert p['two_pct'] is None and p['three_pct']==pytest.approx(1/3)
    zero=build([game(tmp_path,payload([sidearm_player(Tpam='0-0')]),Team3P=0,Team3PA=0)])
    p=zero['splits']['all'][0]
    assert p['three_made']==p['three_attempted']==p['three_missed']==0
    assert p['three_pct'] is None and p['three_shooting_games']==1
    assert p['three_attempted_share'] is None
