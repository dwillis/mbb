import copy
import json
from pathlib import Path

import pytest

from mbb import logs,metadata,scorecard,shooting_scorecard,shooting_report,team_baskets


@pytest.fixture
def matchup():
    data=json.loads((Path(__file__).parent/'fixtures/colgate-team-basket.json').read_text())
    manifest={153:dict(ncaa_id=153,team='Colgate',conference='Patriot',division='I'),
              756:dict(ncaa_id=756,team='Washington',conference='Big Ten',division='I')}
    entry=dict(d8='2026-11-02',h=756,v=153,url='file:///unavailable-test-game.json',
        _metadata=dict(exhibition=False,neutral=False,home_id=756,sources=[]))
    parsed=logs._parse_game_json(data)
    rows=[logs._row(entry,tid,parsed,manifest,'2026-27',1,756,153,'home','visitor') for tid in [153,756]]
    return rows,manifest


def test_verified_basket_allows_both_sides_without_changing_shooting(matchup):
    rows,manifest=matchup;before=copy.deepcopy(rows)
    valid,excluded=scorecard.select_games(rows,manifest,'2026-11-27')
    assert len(valid)==2 and not excluded and rows==before
    colgate,washington=rows
    assert colgate['TeamFG']==27 and colgate['TeamFGA']==62 and colgate['TeamScore']==76
    assert colgate['_verified_team_points']==2 and washington['_verified_opponent_points']==2
    assert team_baskets.points(colgate,'Opponent')==0
    assert scorecard.profile([colgate])['team_unassigned_points']==2
    assert scorecard.profile([washington])['opponent_unassigned_points']==2
    assert set(team_baskets.records()[0]['sources'])<=set(colgate['_metadata_sources'])


@pytest.mark.parametrize('change',[{'Date':'2026-11-03'},{'_team_id':999},{'_opponent_id':999},
    {'TeamScore':78},{'TeamFGA':63},{'_verified_team_points':4,'Date':'2026-11-03'}])
def test_unverified_discrepancies_are_still_rejected(matchup,change):
    row=dict(matchup[0][0],**change)
    assert scorecard.validate_box(row)=='score does not match shooting totals'


def test_later_corrected_feed_does_not_receive_a_second_allowance(matchup):
    row=dict(matchup[0][0],TeamFG=28)
    assert team_baskets.points(row)==0 and scorecard.validate_box(row) is None


def test_team_points_reconcile_margin_in_both_directions_and_splits(matchup):
    for row in matchup[0]:
        data=shooting_scorecard.margin_breakdown([row]);game=data['games'][0]
        assert game['unassigned_margin']==(2 if row['_team_id']==153 else -2)
        assert sum(game[k+'_margin'] for k in ['two','three','free_throw','unassigned'])==row['TeamScore']-row['OpponentScore']
        for s in data['summaries'].values():
            assert sum(s[k+'_margin'] for k in ['two','three','free_throw','unassigned'])==s['margin']
        assert 'Verified team points' in shooting_report.margin_section({'team':row['Team'],'shooting_analysis':{'scoring_margin':data}})


def test_full_analysis_accepts_verified_game_in_memory(matchup):
    rows,manifest=matchup
    meta=metadata.Metadata([dict(date='2026-11-02',teams=[153,756],completed=True,exhibition=False,neutral=False,home_id=756,sources=['official'])])
    report=scorecard.build_report(rows,manifest,meta,153,'2026-27','2026-11-27',min_games=1)
    assert report['summary']['games']==1 and report['summary']['team_unassigned_points']==2
    assert report['diagnostics'][0]['team_unassigned_points']==2
    assert report['shooting_analysis']['scoring_margin']['games'][0]['unassigned_margin']==2
