"""Opt-in browser regression: MBB_BROWSER_TESTS=1 pytest tests/test_chart_tooltips_browser.py."""
import os

import pytest

from mbb import scorecard
from test_scorecard import archive,build

pytestmark=pytest.mark.skipif(os.environ.get('MBB_BROWSER_TESTS')!='1',reason='Set MBB_BROWSER_TESTS=1 to run Chromium interaction checks')


@pytest.mark.parametrize('exclude',[[],[17]])
def test_chart_details_are_visible_on_hover_focus_and_tap(archive,tmp_path,exclude):
    from playwright.sync_api import sync_playwright,expect
    r=build(archive,min_games=1,exclude_opponent_ids=exclude)
    path=scorecard.write_report(r,tmp_path/'preview')
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        page=browser.new_page(viewport={'width':1280,'height':900})
        errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto(path.as_uri(),wait_until='load')
        tooltip=page.get_by_role('tooltip',include_hidden=True)
        point=page.locator('#shooting-cohort-national circle[data-team-id="392"]')
        point.hover()
        expect(tooltip).to_be_visible()
        expect(tooltip).to_contain_text('Maryland')
        expect(tooltip).to_contain_text(f"{r['summary']['three_made']}/{r['summary']['three_attempted']}")
        expect(tooltip).to_contain_text('gap')
        expect(point).to_have_attribute('aria-describedby','chart-tooltip')
        assert point.locator('title').count()==0
        page.locator('#shooting-distribution h2').hover()
        expect(tooltip).to_be_hidden()
        point.focus()
        expect(tooltip).to_be_visible()
        page.keyboard.press('Escape')
        expect(tooltip).to_be_hidden()
        point.click()
        box=point.bounding_box()
        # Leave the point without scrolling it offscreen: the search controls
        # can put the section heading more than one viewport away.
        page.mouse.move(box['x']-24,box['y'])
        expect(tooltip).to_be_visible()  # Click keeps details open after pointer leaves.
        page.mouse.click(box['x']-24,box['y'])
        expect(tooltip).to_be_hidden()
        page.locator('#shooting-distribution').get_by_role('button',name='Conference',exact=True).click()
        point=page.locator('#shooting-cohort-conference circle[data-team-id="392"]')
        point.hover()
        expect(tooltip).to_be_visible()
        expect(tooltip).to_contain_text('Maryland')
        # Detail text is literal, including names containing markup characters.
        page.keyboard.press('Escape')
        point.evaluate("node=>node.setAttribute('data-chart-tip','Sample <b>team</b>: own 1/3; gap -2 pp')")
        point.focus()
        expect(tooltip).to_contain_text('Sample <b>team</b>')
        assert tooltip.locator('b').count()==0
        page.keyboard.press('Escape')
        page.set_viewport_size({'width':390,'height':844})
        point.scroll_into_view_if_needed()
        point.dispatch_event('click')
        expect(tooltip).to_be_visible()
        box=tooltip.bounding_box()
        assert box['x']>=0 and box['x']+box['width']<=390
        assert box['y']>=0 and box['y']+box['height']<=844
        assert not errors,errors
        # Exercise a genuine touch event, rather than relying only on a mouse click.
        touch=browser.new_context(viewport={'width':390,'height':844},has_touch=True,is_mobile=True)
        mobile=touch.new_page();mobile.goto(path.as_uri(),wait_until='load')
        mobile.locator('#shooting-cohort-national circle[data-team-id="392"]').tap()
        expect(mobile.get_by_role('tooltip')).to_be_visible()
        mobile.locator('#shooting-distribution h2').tap()
        expect(mobile.get_by_role('tooltip',include_hidden=True)).to_be_hidden()
        touch.close();browser.close()
