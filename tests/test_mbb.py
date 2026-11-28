import copy
import json
from pathlib import Path
from unittest.mock import Mock, patch
import pytest
from mbb import teams
from mbb.cli import main
from mbb.config import TeamConfig
from mbb.games import GameScraper, valid_game_payload, wmt_api_match_links
from mbb.rosters import fetch, parse_wmt_list

FIXTURES = Path(__file__).parent / 'fixtures'
MD = {'ncaa_id': 392, 'team': 'Maryland', 'url': 'https://umterps.com/sports/mens-basketball'}
PSU = {'ncaa_id': 539, 'team': 'Penn State', 'url': 'https://gopsusports.com/sports/mens-basketball'}


def response(html, url='https://example.com'):
    r = Mock(status_code=200, text=html, url=url)
    return r


def test_heading_validation_ignores_navigation():
    assert teams.page_matches((FIXTURES/'maryland.html').read_text(), '2025-26')
    assert not teams.page_matches('<title>2026-27 Women’s Basketball Roster</title><nav>2025-26 Men’s Basketball Roster</nav>', '2025-26')
    assert not teams.page_matches('<h1>2026-27 Men’s Basketball Roster</h1><nav>2025-26</nav>', '2025-26')


def test_maryland_person_cards_remove_weight_and_major():
    html = (FIXTURES/'maryland.html').read_text()
    TeamConfig.configure([dict(MD, scraper={'type':'person_card', 'url_format':'default'})])
    with patch('requests.get', return_value=response(html)), patch('requests.Session.get', return_value=response(html)):
        rows = fetch(MD, '2025-26')
    assert len(rows) == 4
    assert rows[0].name == 'Darius Adams'
    assert rows[0].height == '6\'5"'
    assert rows[1].previous_school == 'Washington State/Indiana'
    assert all('Weight' not in r.height and 'Major' not in r.previous_school for r in rows)


def test_penn_state_uses_season_fields():
    rows = parse_wmt_list((FIXTURES/'psu.html').read_text(), PSU, '2025-26', PSU['url'])
    assert len(rows) == 4
    freddie = next(r for r in rows if r.name == 'Freddie Dilione V')
    assert freddie.jersey == '5'  # global Nuxt player payload incorrectly carries 4
    assert freddie.previous_school == 'Tennessee'
    assert freddie.height == '6\'5"'
    assert '/season/2025-26/player/' in freddie.url


def test_verification_detects_wmt_list_and_keeps_history():
    html = (FIXTURES/'psu.html').read_text()
    session = Mock()
    session.get.return_value = response(html, PSU['url']+'/roster/season/2025-26')
    result = teams.verify(dict(PSU, verifications={'2024-25':{}}), '2025-26', session)
    assert result['scraper']['type'] == 'wmt_list'
    assert set(result['verifications']) == {'2024-25', '2025-26'}


def test_unverified_and_unknown_teams():
    assert teams.select([MD], season='2025-26', verified=True) == []
    with pytest.raises(ValueError, match='Unknown'):
        teams.select([MD], [999])


def test_season_specific_configuration():
    data = dict(MD, status='unverified', verifications={'2025-26':{'url':'https://old.example/sports/mbkb','scraper':{'type':'table'}}})
    assert teams.select([data], season='2025-26', verified=True)[0]['url'] == 'https://old.example/sports/mbkb'
    assert teams.select([data], season='2026-27', verified=True) == []


@pytest.mark.parametrize('provider,team', [('sidearm',MD),('wmt',PSU)])
def test_game_metadata_validation(provider, team):
    data = json.loads((FIXTURES/(provider+'.json')).read_text())
    assert valid_game_payload(data, team, '2025-26')
    assert not valid_game_payload(data, team, '2024-25')
    assert not valid_game_payload(data, dict(team,ncaa_id=999,team='Other'), '2025-26')
    if provider == 'sidearm':
        data['Game']['PeriodsRegulation'] = 4
        assert not valid_game_payload(data, team, '2025-26')


def test_wmt_selects_men_not_women():
    html = '<a href="/psu/stats/season/10">Women’s Basketball</a><a href="/psu/stats/season/20">Men’s Basketball</a>'
    with patch('mbb.games.wmt_school_domains', return_value={539:'psu'}), patch('mbb.games.requests.get') as get:
        listing = response(''); listing.json.return_value={'data':[]}
        get.side_effect=[response(html), listing]
        assert wmt_api_match_links(PSU, '2025-26') == []
        assert '/20/games' in get.call_args.args[0]


def test_skip_existing_does_not_refetch(tmp_path):
    (tmp_path/'123.json').write_text('{}')
    scraper = GameScraper(skip_existing=True)
    with patch('mbb.games.fetch_game_json') as get:
        assert scraper._fetch_one(MD,'2025-26','123',tmp_path,'umterps.com') == ('skipped',None)
        get.assert_not_called()


def test_sidearm_name_normalization_keeps_season_sport_and_identity_checks():
    team={'team':'Murray State','ncaa_id':454,'aliases':['Murray St']}
    game={'Game':{'Type':'BasketballGame','PeriodsRegulation':2,'Date':'11/10/2026',
                  'HomeTeam':{'Name':'Murray St.'},'VisitingTeam':{'Name':'Alcorn'}}}
    assert valid_game_payload(game,team,'2026-27')
    assert not valid_game_payload(game,team,'2025-26')
    assert not valid_game_payload(game,{'team':'Murray','ncaa_id':999},'2026-27')
    game['Game']['PeriodsRegulation']=4
    assert not valid_game_payload(game,team,'2026-27')
    game['Game']['PeriodsRegulation']=2
    game['Game']['Type']='FootballGame'
    assert not valid_game_payload(game,team,'2026-27')


def test_ncaa_ids_and_membership_are_separate():
    session = Mock()
    session.get.side_effect=[response('<a href="/teams/123456">Maryland</a>'), response('<a href="/teams/history/MBB/392">History</a>')]
    data,n = teams.sync_ncaa([MD], '2025-26',['I'],session)
    assert n == 1 and data[0]['ncaa_id'] == 392
    assert data[0]['memberships']['2025-26']['ncaa_team_id'] == 123456


def test_empty_ncaa_response_preserves_input():
    original=copy.deepcopy(MD)
    session=Mock(); session.get.return_value=response('<h1>Access denied</h1>')
    with pytest.raises(ValueError,match='no team links'):
        teams.sync_ncaa([MD],'2025-26',['I'],session)
    assert MD == original


def test_partial_failure_exit_and_report(tmp_path):
    directory=tmp_path/'teams.json'
    teams.save([dict(MD,status='verified',verification_season='2025-26')],directory)
    report=tmp_path/'report.json'
    with patch('mbb.rosters.fetch',side_effect=ValueError('blocked')):
        assert main(['scrape','-s','2025-26','--teams-file',str(directory),'--report',str(report)]) == 1
    assert json.loads(report.read_text())[0]['error'] == 'blocked'


def test_query_cannot_write(tmp_path):
    from mbb.db import open_db
    path=tmp_path/'rosters.db';database=open_db(path)
    assert main(['query','DELETE FROM rosters','--db',str(path)]) == 1
    assert 'rosters' in database.table_names()


def test_wmt_without_play_by_play_is_unavailable(tmp_path):
    from mbb.games import GameUnavailable
    scraper = GameScraper()
    with patch('mbb.games.wmt_game_id', return_value='123'), patch('mbb.games.fetch_wmt_game_json', side_effect=GameUnavailable()):
        assert scraper._fetch_one(PSU,'2025-26','https://wmt.games/psu/stats/match/full/123',tmp_path,'gopsusports.com','wmt') == ('unavailable',None)
    assert not list(tmp_path.iterdir())


def test_failed_ncaa_sync_does_not_modify_existing_memberships():
    data = [dict(MD,memberships={'2024-25':{'division':'I'}})]
    original = copy.deepcopy(data)
    session=Mock()
    session.get.side_effect=[response('<a href="/teams/123456">Maryland</a><a href="/teams/789">Other</a>'), response('<a href="/teams/history/MBB/392">History</a>'), response('blocked')]
    with pytest.raises(ValueError,match='Cannot identify'):
        teams.sync_ncaa(data,'2025-26',['I'],session)
    assert data == original
