import csv
import json

import pytest

from mbb import shooting_scorecard as shooting,scorecard
from test_scorecard import archive,build


def test_distribution_ranks_ties_means_and_conference_context():
    manifest={1:{'team':'Target','conference':'A'},2:{'team':'Peer','conference':'A','aliases':['Peer Alias']},3:{'team':'Other','conference':'B'}}
    def profile(made,allowed):
        return dict(three_pct=made/10,opp_three_pct=allowed/10,opp_efg=.5,games=5,
            three_made=made,three_attempted=10,opp_three_made=allowed,opp_three_attempted=10)
    profiles={1:profile(2,4),2:profile(3,3),3:profile(2,4)}
    d=shooting.distribution(profiles,manifest,1,{1,2,3})
    assert next(p for p in d['points'] if p['team_id']==2)['aliases']==['Peer Alias']
    gap=next(c for c in d['comparisons'] if c['metric']=='three_gap')
    assert gap['team_value']==pytest.approx(-.2)
    assert gap['national_rank']==2 and gap['national_rank_teams']==3
    assert gap['national_mean']==gap['national_median']==pytest.approx(-.1)
    assert gap['national_percentile']==pytest.approx(100/3)
    assert gap['conference_rank']==2 and gap['conference_peers']==1
    ineligible=shooting.distribution(profiles,manifest,1,{2,3})
    assert ineligible['comparisons'][0]['national_rank'] is None
    assert len(ineligible['points'])==3
    profiles[1]['three_pct']=None
    assert len(shooting.distribution(profiles,manifest,1,{1,2,3})['points'])==2


def baseline_fixture():
    current=dict(_opponent_id=2,_game_key='current',Date='2026-11-10',Opponent='Opponent',W_L='L',
        URL='file:///current.json',Team3P=2,Team3PA=10,Opponent3P=5,Opponent3PA=10)
    other=[]
    for i,(made,attempts) in enumerate([(1,2),(1,2),(4,16)]):
        other.append(dict(_game_key=f'other-{i}',URL=f'file:///other-{i}.json',
            Team3P=made,Team3PA=attempts,Opponent3P=2,Opponent3PA=5))
    reverse=dict(current,Team3P=5,Team3PA=10,Opponent3P=2,Opponent3PA=10)
    return current,{2:[reverse]+other},{2:{'current','other-0','other-1','other-2'}}


def test_matchup_expectations_pool_other_games_and_exclude_current_matchup():
    row,grouped,known=baseline_fixture()
    d=shooting.expectations([row],grouped,known,.8);g=d['games'][0]
    assert g['other_games']==g['other_known_games']==3
    assert g['other_game_coverage']==1
    assert g['opponent_baseline_made']==6 and g['opponent_baseline_attempted']==20
    assert g['opponent_baseline_pct']==pytest.approx(.3)
    assert g['opponent_expected_made']==pytest.approx(3)
    assert g['opponent_points_above_baseline']==pytest.approx(6)
    assert g['team_baseline_pct']==pytest.approx(.4)
    assert g['team_expected_made']==pytest.approx(4)
    assert g['team_points_above_baseline']==pytest.approx(-6)
    assert 'file:///current.json' not in g['baseline_sources']
    assert d['summaries']['opponent']['points_above_baseline_per_game']==pytest.approx(6)


def test_other_game_coverage_is_checked_after_current_game_is_removed():
    row,grouped,known=baseline_fixture();known[2].add('missing')
    d=shooting.expectations([row],grouped,known,.8)
    assert d['games'][0]['other_game_coverage']==.75
    assert not d['games'][0]['opponent_available']
    assert d['games'][0]['opponent_expected_made'] is None
    assert d['summaries']['opponent']['matched_games']==0
    assert d['summaries']['opponent']['actual_made'] is None
    assert d['summaries']['opponent']['expected_made'] is None


def test_expectation_summary_uses_only_matched_games():
    row,grouped,known=baseline_fixture()
    missing=dict(row,_opponent_id=3,_game_key='unavailable',Opponent='Missing',Opponent3P=4)
    grouped[3]=[];known[3]={'unavailable'}
    d=shooting.expectations([row,missing],grouped,known,.8)
    s=d['summaries']['opponent']
    assert s['included_games']==2 and s['matched_games']==1
    assert s['actual_made']==5 and s['actual_attempted']==10
    assert s['expected_made']==pytest.approx(3)
    assert d['games'][1]['opponent_actual_made']==4
    assert d['games'][1]['opponent_expected_made'] is None


def test_zero_baseline_attempts_remain_unavailable_for_that_side_only():
    row,grouped,known=baseline_fixture()
    for g in grouped[2][1:]:g.update(Team3P=0,Team3PA=0)
    d=shooting.expectations([row],grouped,known,.8)
    g=d['games'][0]
    assert not g['opponent_available'] and g['opponent_baseline_pct'] is None
    assert g['team_available'] and g['team_baseline_pct']==pytest.approx(.4)


def test_wilson_reference_intervals_cover_boundary_and_small_samples():
    assert shooting.wilson(0,0)==(None,None)
    low,high=shooting.wilson(0,10)
    assert low==0 and high==pytest.approx(.2775328,abs=1e-6)
    low,high=shooting.wilson(10,10)
    assert low==pytest.approx(.7224672,abs=1e-6) and high==pytest.approx(1)
    low,high=shooting.wilson(5,10)
    assert low<.5<high and low==pytest.approx(1-high)


def test_scoring_components_reconcile_for_every_game_and_split(archive):
    full=build(archive);without=build(archive,exclude_opponent_ids=[17])
    for report in [full,without]:
        data=report['shooting_analysis']['scoring_margin']
        assert len(data['games'])==report['summary']['games']
        for g in data['games']:
            assert g['two_margin']+g['three_margin']+g['free_throw_margin']==g['margin']
        for split,s in data['summaries'].items():
            assert s['two_margin']+s['three_margin']+s['free_throw_margin']==s['margin']
            if s['games']:assert s['margin_per_game']==pytest.approx(report['splits'][split]['margin'])
    s=without['shooting_analysis']['scoring_margin']['summaries']['all']
    assert (s['two_margin'],s['three_margin'],s['free_throw_margin'],s['margin'])==(12,-54,45,3)
    assert all(g['opponent']!='Alcorn State' for g in without['shooting_analysis']['expectations']['games'])
    assert next(p for p in without['shooting_analysis']['distribution']['points'] if p['team_id']==392)['three_attempted']==162


def test_new_sections_and_downloads_render_with_missing_opponent_baselines(archive,tmp_path):
    from bs4 import BeautifulSoup
    r=build(archive);scorecard.write_report(r,tmp_path)
    for file in ['shooting_teams.csv','shooting_comparisons.csv','scoring_margins.csv',
                 'scoring_margin_summary.csv','shooting_expectations.csv','shooting_expectation_summary.csv']:
        assert (tmp_path/file).exists()
    assert len(list(csv.DictReader((tmp_path/'scoring_margins.csv').open())))==8
    assert len(list(csv.DictReader((tmp_path/'shooting_expectations.csv').open())))==8
    assert json.loads((tmp_path/'scorecard.json').read_text())['shooting_analysis']
    dom=BeautifulSoup((tmp_path/'report.html').read_text(),'html.parser')
    assert dom.select_one('#shooting-distribution svg')
    assert dom.select_one('#scoring-margin svg')
    assert dom.select_one('#shooting-expectations')
    assert 'not prediction intervals' in dom.select_one('#shooting-expectations').text
    for group in ['shooting-cohort','scoring-split','shooting-expectation']:
        assert len(dom.select(f'[data-shooting-panel="{group}"]:not([hidden])'))==1
