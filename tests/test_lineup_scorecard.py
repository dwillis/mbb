import json

import pytest

from mbb import lineup_scorecard as ls, metadata


MANIFEST = {1: {'team': 'Maryland', 'conference': 'A'},
            2: {'team': 'Peer', 'conference': 'A'},
            3: {'team': 'Other', 'conference': 'B'}}


def shares(values):
    total=sum(values.values())
    return {k:dict(share=v/total,minutes=v,name=k) for k,v in values.items()}


def row(tmp_path, tid, day, minutes=None, duration=40):
    path=tmp_path/f'{tid}-{day}.json'
    minutes=minutes if minutes is not None else [40]*5
    data={'Game':{'HomeTeam':{'Name':MANIFEST[tid]['team'], 'NcaaSchoolCode':tid},
                  'VisitingTeam':{'Name':'Opponent'}},
          'Stats':{'HomeTeam':{'PlayerGroups':{'Players':{'Values':[
              dict(Uni=str(i),Name=f'Player {i}',Minutes=str(value),Fgam='0-0')
              for i,value in enumerate(minutes)]}}}}}
    path.write_text(json.dumps(data))
    return dict(_team_id=tid,_game_key=metadata.key(f'2026-11-{day:02}',tid,999),
                _minutes=duration,Opponent='Opponent',URL=path.as_uri())


def build(rows, expected=None, coverage=None, **kwargs):
    return ls.build_report(rows,MANIFEST,'2000-01',1,expected or {},
        coverage or {t:{'eligible':True} for t in MANIFEST},[2,3],
        kwargs.get('min_games',2),kwargs.get('min_coverage',.8))


def test_overlap_identical_transfer_and_disjoint_rotations():
    a=shares({'a':40,'b':40,'c':40,'d':40,'e':40})
    b=shares({'a':30,'b':40,'c':40,'d':40,'e':40,'f':10})
    assert ls.overlap(a,a)==pytest.approx(1)
    assert ls.overlap(a,b)==pytest.approx(.95)
    assert ls.overlap(a,shares({'f':200}))==0


def test_overtime_normalization_and_complete_minutes(tmp_path):
    a=row(tmp_path,1,1,[40]*5)
    b=row(tmp_path,1,2,[45]*5,duration=45)
    data=build([a,b])
    assert data['target']['continuity']==pytest.approx(1)
    assert data['target']['complete_minute_games']==2
    assert data['games'][0]['continuity']==pytest.approx(1)


@pytest.mark.parametrize('minutes',[[40,40,40,40,20],[40,40,40,40,''],[41,40,40,40,39]])
def test_partial_missing_or_impossible_minutes_are_not_normalized_away(tmp_path,minutes):
    a=row(tmp_path,1,1)
    b=row(tmp_path,1,2,minutes)
    data=build([a,b])
    assert data['target']['complete_minute_games']==1
    assert data['target']['continuity'] is None
    assert data['games'][0]['reason']
    assert data['rank'] is None


def test_rounding_tolerance_and_duplicate_jerseys(tmp_path):
    a=row(tmp_path,1,1,[39,40,40,40,40])
    b=row(tmp_path,1,2)
    assert build([a,b])['target']['complete_minute_games']==2
    path=tmp_path/'1-2.json';raw=json.loads(path.read_text())
    raw['Stats']['HomeTeam']['PlayerGroups']['Players']['Values'][1]['Uni']='0'
    path.write_text(json.dumps(raw))
    data=build([a,b])
    assert data['target']['complete_minute_games']==1
    assert 'duplicate' in data['games'][0]['reason']


def test_known_missing_game_breaks_adjacency_and_coverage(tmp_path):
    a=row(tmp_path,1,1);c=row(tmp_path,1,3)
    expected={1:{a['_game_key'],metadata.key('2026-11-02',1,999),c['_game_key']}}
    data=build([a,c],expected)
    assert data['target']['known_games']==3
    assert data['target']['known_pairs']==2
    assert data['target']['usable_pairs']==0
    assert data['target']['pair_coverage']==0
    assert all(g['continuity'] is None for g in data['games'])


def test_unusable_middle_game_is_not_bridged(tmp_path):
    rows=[row(tmp_path,1,1),row(tmp_path,1,2,[40]*4),row(tmp_path,1,3)]
    data=build(rows)
    assert data['target']['usable_pairs']==0 and len(data['games'])==2


def test_intentional_exclusion_omits_touching_pairs_without_new_adjacency(tmp_path):
    a,b,c,d=[row(tmp_path,1,day) for day in [1,2,3,4]]
    data=ls.build_report([a,c,d],MANIFEST,'2000-01',1,
        {1:{r['_game_key'] for r in [a,b,c,d]}},{t:{'eligible':True} for t in MANIFEST},[],2,.8,
        excluded_game_keys={b['_game_key']})
    t=data['target']
    assert t['analysis_excluded_pairs']==2 and t['known_games']==3
    assert t['known_pairs']==t['usable_pairs']==1 and t['pair_coverage']==1
    assert data['games'][0]['previous_game_key']==c['_game_key']
    assert data['games'][0]['game_key']==d['_game_key']


def test_mean_weights_pairs_equally_and_reports_minute_changes(tmp_path):
    rows=[row(tmp_path,1,1),row(tmp_path,1,2,[30,40,40,40,40,10]),
          row(tmp_path,1,3,[30,40,40,40,40,10])]
    data=build(rows)
    assert data['target']['continuity']==pytest.approx(.975)
    changes=data['games'][0]['biggest_changes']
    assert changes[0]['share_change']==pytest.approx(-.05)
    assert changes[0]['previous_minutes']==40 and changes[0]['minutes']==30


def test_separate_eligible_pool_means_and_rank_exclude_target(tmp_path):
    rows=[row(tmp_path,1,1),row(tmp_path,1,2,[30,40,40,40,40,10]),
          row(tmp_path,2,1),row(tmp_path,2,2),
          row(tmp_path,3,1),row(tmp_path,3,2,[0,0,0,0,0,40,40,40,40,40])]
    data=build(rows)
    assert data['rank']==2 and data['rank_teams']==3
    assert data['stability_percentile']==50
    assert data['comparisons'][0]['mean_continuity']==pytest.approx(.5)
    assert data['comparisons'][0]['teams']==2
    assert data['comparisons'][1]['mean_continuity']==1
    coverage={t:{'eligible':t!=1} for t in MANIFEST}
    ineligible=build(rows,coverage=coverage)
    assert ineligible['rank'] is None and ineligible['rank_teams']==2
    assert ineligible['target']['continuity']==pytest.approx(.95)


def test_ties_minimum_games_and_pair_coverage(tmp_path):
    rows=[row(tmp_path,t,d) for t in MANIFEST for d in [1,2]]
    data=build(rows)
    assert data['rank']==1 and data['stability_percentile']==50
    assert build(rows,min_games=3)['rank_teams']==0
    expected={1:{r['_game_key'] for r in rows if r['_team_id']==1}|{metadata.key('2026-11-03',1,999)}}
    assert not build(rows,expected)['target']['eligible']
    assert build(rows,expected,min_coverage=.5)['target']['eligible']


def test_missing_sources_and_no_player_data_degrade_to_coverage(tmp_path):
    a=row(tmp_path,1,1);b=row(tmp_path,1,2)
    (tmp_path/'1-1.json').unlink()
    (tmp_path/'1-2.json').write_text('{}')
    data=build([a,b])
    assert data['target']['complete_minute_games']==0
    assert data['target']['continuity'] is None
    assert len(data['teams'])==3


def test_wmt_seconds_and_explicit_team_identity(tmp_path):
    a=row(tmp_path,1,1)
    path=tmp_path/'wmt.json'
    data={'data':{'competitors':[{'schoolId':1,'teamId':123}], 'players':{'data':[
        dict(team_id=123,xml_name=f'Player {i}',xml_uni=str(i),games_played=1,
             statistic=[{'period':0,'statistic':{'sGames':1,'sMinutesPlayed':2400}}])
        for i in range(5)]}}}
    path.write_text(json.dumps(data))
    b=dict(a,_game_key=metadata.key('2026-11-02',1,999),URL=path.as_uri())
    assert build([a,b])['target']['continuity']==pytest.approx(1)
