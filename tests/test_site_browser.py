"""Opt-in browser checks under a GitHub Pages-style project prefix."""
from functools import partial
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
import os
from threading import Thread
from zipfile import ZipFile

import pytest

from mbb import site
from test_site import publication_inputs
from test_scorecard import archive

pytestmark=pytest.mark.skipif(os.environ.get('MBB_BROWSER_TESTS')!='1',reason='Set MBB_BROWSER_TESTS=1 for browser checks')


def test_site_navigation_search_coverage_and_downloads(publication_inputs,tmp_path):
    from playwright.sync_api import sync_playwright,expect
    site.build(publication_inputs,tmp_path/'mbb','2026-27')
    class QuietHandler(SimpleHTTPRequestHandler):
        def log_message(self,*args):pass
    server=ThreadingHTTPServer(('127.0.0.1',0),partial(QuietHandler,directory=str(tmp_path)))
    thread=Thread(target=server.serve_forever,daemon=True);thread.start()
    root=f'http://127.0.0.1:{server.server_port}/mbb/'
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True)
            page=browser.new_page(viewport={'width':1280,'height':900})
            errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            response=page.goto(root,wait_until='networkidle');assert response.status==200
            page.locator('#team-search').fill('MARY-LAND')
            expect(page.locator('.team-card:visible')).to_have_count(1)
            page.locator('#team-search').fill('no matching school')
            expect(page.locator('.team-card:visible')).to_have_count(0)
            expect(page.locator('#team-status')).to_contain_text('No matching')
            page.locator('#team-search').fill('')
            page.get_by_role('link',name='Open scorecard',exact=True).click()
            page.get_by_label('Exclude a game').select_option(label='2026-11-16 · vs. Alcorn State · W 117–57')
            page.get_by_role('button',name='Show scorecard').click()
            page.wait_for_url('**/without-2026-11-16-alcorn-state/index.html')
            expect(page.locator('#analysis-exclusion-note')).to_contain_text('Without Alcorn State (2026-11-16)')
            expect(page.get_by_label('Exclude a game')).to_have_value('index.html')
            page.locator('#efficiency-team-search').fill('Bucknell')
            page.locator('#efficiency-team-results button[data-team-id="83"]').click()
            expect(page.locator('#shooting-team-selected [data-selected-team="83"]')).to_have_count(1)
            page.locator('#analysis-exclusion-note').get_by_role('link',name='Open the full report').click()
            assert page.url==root+'2026-27/maryland/index.html'
            page.get_by_role('navigation',name='Main navigation').get_by_role('link',name='Downloads',exact=True).click()
            expect(page.get_by_role('heading',name='Take the data with you.')).to_be_visible()
            with page.expect_download() as info:
                page.get_by_role('link',name='Download all data (.zip)',exact=True).last.click()
            download=info.value;download.save_as(tmp_path/'saved.zip')
            with ZipFile(tmp_path/'saved.zip') as archive_file:
                assert 'scorecard.json' in archive_file.namelist()
                assert 'file://' not in archive_file.read('games.csv').decode()
            page.get_by_role('navigation',name='Main navigation').get_by_role('link',name='Updates & coverage',exact=True).click()
            page.locator('#coverage-search').fill('Maryland')
            expect(page.locator('#coverage-rows tr:visible')).to_have_count(1)
            page.locator('#coverage-eligibility').select_option('false')
            expect(page.locator('#coverage-rows tr:visible')).to_have_count(0)
            page.locator('#coverage-eligibility').select_option('all')
            page.set_viewport_size({'width':390,'height':844})
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            page.get_by_role('navigation',name='Main navigation').get_by_role('link',name='Scorecards',exact=True).click()
            expect(page.locator('.team-card')).to_be_visible()
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            assert not errors,errors
            browser.close()
    finally:
        server.shutdown();server.server_close();thread.join(timeout=2)
