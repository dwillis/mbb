import copy
import json
from pathlib import Path
from unittest.mock import patch
import pytest
from mbb import espn,teams,rosters
from mbb.membership import sync_espn
from mbb.config import TeamConfig
from mbb.cli import main
F=Path(__file__).parent/'fixtures'
MD={'ncaa_id':392,'team':'Maryland','espn_id':'120','url':'https://umterps.com/sports/mens-basketball'}


def test_membership_snapshot_maps_every_institution_once():
    data=json.loads((F/'espn_membership.json').read_text())
    actual,count=sync_espn(teams.load(),'2026-27',payload=data)
    selected=teams.select(actual,division='I',season='2026-27')
    assert count==365 and len(selected)==365
    assert len({t['ncaa_id'] for t in selected})==365
    # Men's-only schools, new DI entrants, and programs that left DI.
    assert {141,741,470}<={t['ncaa_id'] for t in selected}
    assert 599 not in {t['ncaa_id'] for t in selected}
    assert next(t for t in selected if t['ncaa_id']==470)['division']=='I'


def test_membership_wrong_season_or_sport_rejected():
    data=json.loads((F/'espn_membership.json').read_text())
    with pytest.raises(ValueError,match='sport or season'):
        sync_espn(teams.load(),'2025-26',payload=data)
    data['sports'][0]['leagues'][0]['id']='54'
    with pytest.raises(ValueError,match='sport or season'):
        sync_espn(teams.load(),'2026-27',payload=data)


def test_membership_mapping_failure_preserves_input():
    data=json.loads((F/'espn_membership.json').read_text())
    data['sports'][0]['leagues'][0]['groups'][0]['teams'][0]['location']='Unknown College'
    data['sports'][0]['leagues'][0]['groups'][0]['teams'][0]['id']='999999'
    original=teams.load();before=copy.deepcopy(original)
    with pytest.raises(ValueError,match='Unmapped'):
        sync_espn(original,'2026-27',payload=data)
    assert original==before


def test_roster_rejects_wrong_identity_and_season():
    data=json.loads((F/'espn_roster.json').read_text())
    assert espn.valid_identity(data,{'espn_id':data['team']['id']},'2026-27')
    assert not espn.valid_identity(data,{'espn_id':'9999'},'2026-27')
    assert not espn.valid_identity(data,{'espn_id':data['team']['id']},'2025-26')


def test_summary_rejects_nonfinal_wrong_sport_and_wrong_opponents():
    event=json.loads((F/'espn_schedule.json').read_text())['events'][0]
    data=json.loads((F/'espn_summary.json').read_text())
    assert espn.valid_summary(data,event,'2026-27')
    assert not espn.valid_summary(data,event,'2025-26')
    data['header']['uid']='s:40~l:54~e:1'
    assert not espn.valid_summary(data,event,'2026-27')
    data=json.loads((F/'espn_summary.json').read_text());data['header']['competitions'][0]['competitors'][0]['id']='9999'
    assert not espn.valid_summary(data,event,'2026-27')
    data=json.loads((F/'espn_summary.json').read_text());data['header']['competitions'][0]['status']['type']['completed']=False
    assert not espn.valid_summary(data,event,'2026-27')


@pytest.mark.parametrize('inst,expected_name,jersey',[(128,'Cayden Vasko','0'),(742,'Jaylen Curry','0'),(463,'Connor Essegian','0')])
def test_rendered_wmt_fields_override_stale_global_payload(inst,expected_name,jersey):
    from bs4 import BeautifulSoup
    t={'ncaa_id':inst,'team':'Test','url':'https://example.com/sports/mens-basketball'}
    rows=rosters.parse_rendered_wmt(BeautifulSoup((F/f'wmt_{inst}.html').read_text(),'html.parser'),t,'2026-27')
    assert rows[0].name==expected_name and rows[0].jersey==jersey
    assert rows[0].height and rows[0].year


def test_selected_dropdown_confirms_season_but_navigation_cannot():
    html="<h1>Men's Basketball Roster</h1><select name='season'><option selected>2026-27</option></select>"
    assert teams.page_matches(html,'2026-27')
    assert not teams.page_matches(html,'2025-26')


def test_auto_roster_falls_back_to_espn_and_reports_source(tmp_path):
    directory=tmp_path/'teams.json'
    teams.save([dict(MD,memberships={'2026-27':{'division':'I'}})],directory)
    from mbb.models import Player
    rows=[Player(team_id=392,team='Maryland',name='Test Player',season='2026-27')]
    report=tmp_path/'report.json'
    with patch('mbb.espn.roster',return_value=(rows,'https://source.example')):
        assert main(['scrape','-s','2026-27','--teams-file',str(directory),'--out',str(tmp_path/'roster.csv'),'--report',str(report)])==0
    assert json.loads(report.read_text())[0]['source']=='espn'


def test_wmt_coaching_rows_are_excluded():
    from bs4 import BeautifulSoup
    soup=BeautifulSoup((F/'wmt_463.html').read_text(),'html.parser')
    coach=BeautifulSoup(str(soup.select_one('tr')).replace('/roster/player/','/roster/coaches/'),'html.parser')
    soup.append(coach)
    rows=rosters.parse_rendered_wmt(soup,MD,'2026-27')
    assert len(rows)==2


def test_game_collection_deduplicates_shared_event_and_skips_future(tmp_path):
    event=json.loads((F/'espn_schedule.json').read_text())['events'][0]
    summary=json.loads((F/'espn_summary.json').read_text())
    opponent={'ncaa_id':83,'team':'Opponent','espn_id':event['competitions'][0]['competitors'][1]['id']}
    with patch('mbb.espn.schedule',return_value=([event],[{'id':'future'}],'https://source.example')), patch('mbb.espn.get_json',return_value=summary) as get:
        result=espn.collect_games([MD,opponent],'2026-27',tmp_path,workers=2)
    assert get.call_count==1
    assert len(result)==2
    assert result[0]['event_ids']==result[1]['event_ids']
    assert all(r['saved']==1 and r['upcoming']==1 and not r['failed'] for r in result)


def test_supplement_only_fills_missing_fields_for_matching_players():
    from mbb.models import Player
    official=[Player(team_id=392,team='Maryland',name='José Smith',jersey='0',height='',year='Senior')]
    fallback=[Player(team_id=392,team='Maryland',name='Jose Smith',jersey='9',height='6\'5"',year='Junior'),Player(team_id=392,team='Maryland',name='Other Player',height='7\'0"')]
    fields=espn.supplement_missing(official,fallback)
    assert fields=={'height':1}
    assert official[0].jersey=='0' and official[0].year=='Senior' and official[0].height=='6\'5"'


@pytest.mark.parametrize('source_args',[[],['--source','auto'],['--source','athletics']])
def test_games_default_to_athletics_even_with_espn_membership(tmp_path,source_args):
    from mbb.games import GameOutcome
    directory=tmp_path/'teams.json'
    teams.save([dict(MD,status='verified',verification_season='2026-27',memberships={'2026-27':{'division':'I'}})],directory)
    with patch('mbb.cli.GameScraper') as scraper,patch('mbb.espn.collect_games') as espn_games:
        scraper.return_value.__enter__.return_value.scrape_all.return_value=[GameOutcome(392,'Maryland',found=1,saved=1)]
        result=main(['games','-s','2026-27','--teams-file',str(directory),'--report',str(tmp_path/'games.json'),*source_args])
    assert result==0
    scraper.return_value.__enter__.return_value.scrape_all.assert_called_once()
    espn_games.assert_not_called()


def test_games_espn_requires_explicit_selection(tmp_path):
    directory=tmp_path/'teams.json'
    teams.save([dict(MD,memberships={'2026-27':{'division':'I'}})],directory)
    with patch('mbb.cli.GameScraper') as scraper,patch('mbb.espn.collect_games',return_value=[{'team_id':392,'saved':1,'failed':0}]) as espn_games:
        result=main(['games','-s','2026-27','--source','espn','--teams-file',str(directory),'--report',str(tmp_path/'games.json')])
    assert result==0
    espn_games.assert_called_once()
    scraper.assert_not_called()
