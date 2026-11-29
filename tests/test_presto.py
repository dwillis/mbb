from pathlib import Path
import pytest
from mbb import presto,logs,player_scorecard

URL='https://ccsubluedevils.com/sports/mbkb/2026-27/boxscores/20261102_q608.xml'
MANIFEST={127:{'team':'Central Connecticut'},690:{'team':'Temple'}}
@pytest.fixture
def html():return (Path(__file__).parent/'fixtures/presto/ccsu-temple.html').read_text()

def test_official_totals_players_and_provenance(html):
    data=presto.parse_boxscore(html,URL,'2026-27',MANIFEST)
    assert data['Provider']=='PrestoSports' and data['SourceURL']==URL
    game=data['Game'];assert game['HomeTeam']['Score']==68 and game['VisitingTeam']['Score']==56
    assert game['VisitingTeam']['NcaaSchoolCode']==127
    assert game['VisitingTeam']['PeriodScores']==[16,40]
    parsed=logs._parse_game_json(data)
    assert parsed['visitor']['stats']['fg']==21 and parsed['visitor']['stats']['pa']==21
    players=player_scorecard.parse_sidearm(data,'VisitingTeam')
    p=next(p for p in players if p['name']=='Raphel Laurent')
    assert p['minutes']==26 and p['fg']==6 and p['three_made']==1
    assert len(players)==11 and data['Plays']

def test_wrong_sport_season_unfinished_and_inconsistent_scores_rejected(html):
    for url in [URL.replace('/mbkb/','/wbkb/'),URL.replace('2026-27','2025-26')]:
        with pytest.raises(ValueError):presto.parse_boxscore(html,url,'2026-27',MANIFEST)
    with pytest.raises(ValueError,match='not final'):presto.parse_boxscore(html.replace('Final','Preview'),URL,'2026-27',MANIFEST)
    with pytest.raises(ValueError,match='disagree'):presto.parse_boxscore(html.replace('21-60','20-60'),URL,'2026-27',MANIFEST)
