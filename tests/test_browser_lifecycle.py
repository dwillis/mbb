"""A failed Chromium launch must not poison the next school's fallback."""
import asyncio
from unittest.mock import Mock, patch
import pytest
from mbb.games import GameScraper


def test_failed_launch_stops_driver_before_retry():
    first, second = Mock(), Mock()
    first.chromium.launch.side_effect = RuntimeError("Executable doesn't exist at /missing/chromium")
    browser = second.chromium.launch.return_value
    manager = Mock()
    manager.start.side_effect = [first, second]
    with patch('playwright.sync_api.sync_playwright', return_value=manager):
        with GameScraper() as scraper:
            with pytest.raises(RuntimeError, match='uv run playwright install chromium'):
                scraper._get_browser()
            first.stop.assert_called_once()
            assert scraper._pw is None and scraper._browser is None
            assert scraper._get_browser() is browser
            assert scraper._get_browser() is browser
            second.chromium.launch.assert_called_once()
        browser.close.assert_called_once()
        second.stop.assert_called_once()
        assert scraper._pw is None and scraper._browser is None


def test_browser_close_failure_still_stops_driver():
    scraper = GameScraper()
    browser, driver = Mock(), Mock()
    scraper._browser, scraper._pw = browser, driver
    browser.close.side_effect = RuntimeError('browser disconnected')
    with pytest.raises(RuntimeError, match='browser disconnected'):
        scraper.__exit__()
    driver.stop.assert_called_once()
    assert scraper._pw is None and scraper._browser is None


def test_real_sync_driver_can_restart_after_launch_failure():
    # The real driver starts locally; Chromium is mocked so this needs no
    # browser installation or network. This reproduces the leaked-loop bug.
    from playwright.sync_api import BrowserType
    with patch.object(BrowserType, 'launch', side_effect=RuntimeError('launch failed')):
        with GameScraper() as scraper:
            for _ in range(2):
                with pytest.raises(RuntimeError, match='^launch failed$'):
                    scraper._get_browser()
                with pytest.raises(RuntimeError, match='no running event loop'):
                    asyncio.get_running_loop()


def test_modern_sidearm_stats_links_do_not_require_browser():
    from mbb.games import fetch_game_ids_static
    response=Mock()
    response.text='''<h1>Men's Basketball Cumulative Statistics</h1>
      <a href="/sports/mens-basketball/stats/2026/new-haven/boxscore/16508">New Haven</a>
      <a href="/sports/mens-basketball/stats/2026/njit/boxscore/16509">NJIT</a>
      <a href="/sports/mens-basketball/stats/2026/new-haven/boxscore/16508">Duplicate</a>
      <a href="/sports/womens-basketball/stats/2026/njit/boxscore/99999">Other sport</a>
      <a href="https://opponent.example/boxscore/88888">Other site</a>'''
    with patch('mbb.games.requests.get',return_value=response):
        assert fetch_game_ids_static('https://scarletknights.com/sports/mens-basketball','2026-27')==['16508','16509']


def test_legacy_sidearm_stats_query_ids_still_work():
    from mbb.games import fetch_game_ids_static
    response=Mock()
    response.text='<section id="game-team"><a href="/boxscore.aspx?id=123&amp;path=mbball">Game</a></section>'
    with patch('mbb.games.requests.get',return_value=response):
        assert fetch_game_ids_static('https://example.com/sports/mens-basketball','2026-27')==['123']


def test_browser_timeout_is_reported_as_discovery_error(tmp_path):
    from mbb.games import _NeedsBrowser
    team={'ncaa_id':275,'team':'Harvard','url':'https://gocrimson.com/sports/mens-basketball'}
    BrowserTimeout=type('TimeoutError',(Exception,),{})
    with GameScraper(data_dir=tmp_path) as scraper:
        with patch.object(scraper,'_requests_discovery',side_effect=_NeedsBrowser()), patch.object(scraper,'discover',side_effect=BrowserTimeout('page blocked')):
            outcome=scraper.scrape_all([team],'2026-27')[0]
    assert outcome.error=='Browser discovery timed out: page blocked'
    assert outcome.status=='error'
