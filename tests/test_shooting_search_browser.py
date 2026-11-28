"""Opt-in interaction checks for searchable shooting comparisons."""
import os

import pytest

from mbb import scorecard
from test_scorecard import archive,build

pytestmark=pytest.mark.skipif(os.environ.get('MBB_BROWSER_TESTS')!='1',reason='Set MBB_BROWSER_TESTS=1 to run Chromium interaction checks')


@pytest.mark.parametrize('exclude',[[],[17]])
def test_search_highlights_multiple_teams_and_preserves_cohorts(archive,tmp_path,exclude):
    from playwright.sync_api import sync_playwright,expect
    r=build(archive,min_games=1,exclude_opponent_ids=exclude)
    points=r['shooting_analysis']['distribution']['points']
    first=next(p for p in points if p['conference']!=r['conference'])
    second=next(p for p in points if p['team_id'] not in [392,first['team_id']])
    first['aliases']=['Café <comparison> "alias"']
    path=scorecard.write_report(r,tmp_path/'preview')
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        page=browser.new_page(viewport={'width':1280,'height':900})
        errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto(path.as_uri(),wait_until='load')
        picker=page.locator('#shooting-team-picker')
        search=picker.locator('input')
        results=page.locator('#shooting-team-results')
        first_point=page.locator(f'#shooting-cohort-national circle[data-team-id="{first["team_id"]}"]')
        before=first_point.evaluate('n=>[n.getAttribute("cx"),n.getAttribute("cy"),n.getAttribute("r"),n.getAttribute("fill")]')
        search.fill('CAFE comparison ALIAS')
        expect(results.locator('button')).to_have_count(1)
        expect(results).to_contain_text(first['team'])
        search.press('ArrowDown');page.keyboard.press('Enter')
        expect(picker.get_by_role('button',name='Remove '+first['team'],exact=True)).to_be_visible()
        expect(results).to_be_hidden()
        search.fill(str(second['team_id']));results.locator(f'button[data-team-id="{second["team_id"]}"]').click()
        for cohort in ['national','conference']:
            panel=page.locator('#shooting-cohort-'+cohort)
            colors=[]
            for team in [first,second]:
                node=panel.locator(f'circle[data-team-id="{team["team_id"]}"]')
                assert node.evaluate('n=>n.style.display')!='none'
                expect(node).to_have_attribute('data-highlighted','true')
                colors.append(node.get_attribute('fill'))
                expect(panel.locator(f'text[data-label-team-id="{team["team_id"]}"]')).to_have_text(team['team'])
            assert len(set(colors))==2 and '#b71936' not in colors
            expect(panel.locator('circle[data-team-id="392"]')).to_have_attribute('fill','#b71936')
        assert first_point.evaluate('n=>[n.getAttribute("cx"),n.getAttribute("cy")]')==before[:2]
        page.locator('#shooting-distribution').get_by_role('button',name='Conference',exact=True).click()
        conference=page.locator('#shooting-cohort-conference')
        expect(conference.locator('[data-shooting-count]')).to_contain_text('selected comparison')
        peer=conference.locator(f'circle[data-team-id="{first["team_id"]}"]')
        peer.hover()
        expect(page.get_by_role('tooltip')).to_contain_text(first['team'])
        picker.get_by_role('button',name='Remove '+first['team'],exact=True).click()
        expect(peer).to_be_hidden()
        picker.get_by_role('button',name='Clear added teams',exact=True).click()
        expect(page.locator('[data-selected-team]')).to_have_count(0)
        assert first_point.get_attribute('r')==before[2]
        assert first_point.get_attribute('fill')==before[3]
        base_count=sum(p['conference']==r['conference'] for p in points)
        expect(conference.locator('circle:visible')).to_have_count(base_count)
        search.fill('nonexistent team xyz')
        expect(results).to_contain_text('No additional matching teams')
        search.press('Escape');expect(results).to_be_hidden()
        # Search and add with a touch screen, including narrow layouts.
        touch=browser.new_context(viewport={'width':390,'height':844},has_touch=True,is_mobile=True)
        mobile=touch.new_page();mobile.goto(path.as_uri(),wait_until='load')
        mobile.locator('#shooting-team-search').fill(first['team'])
        mobile.locator(f'#shooting-team-results button[data-team-id="{first["team_id"]}"]').tap()
        expect(mobile.locator('#shooting-team-picker').get_by_role('button',name='Remove '+first['team'],exact=True)).to_be_visible()
        assert mobile.evaluate('document.documentElement.scrollWidth<=innerWidth')
        mobile.locator('#shooting-team-picker').get_by_role('button',name='Clear added teams',exact=True).tap()
        expect(mobile.locator('[data-selected-team]')).to_have_count(0)
        assert not errors,errors
        touch.close();browser.close()
