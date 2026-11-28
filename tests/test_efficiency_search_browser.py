"""Opt-in browser regression for offense/defense team highlights."""
import os

import pytest

from mbb import scorecard
from test_scorecard import archive,build

pytestmark=pytest.mark.skipif(os.environ.get('MBB_BROWSER_TESTS')!='1',reason='Set MBB_BROWSER_TESTS=1 to run Chromium interaction checks')


@pytest.mark.parametrize('exclude',[[],[17]])
def test_efficiency_search_preserves_splits_and_handles_missing_games(archive,tmp_path,exclude):
    from playwright.sync_api import sync_playwright,expect
    r=build(archive,min_games=1,exclude_opponent_ids=exclude)
    first=next(p for p in r['scatter'] if p['team_id']==83)  # No usable wins in fixture.
    second=next(p for p in r['scatter'] if p['team_id'] not in [392,83])
    first['aliases']=['Café <comparison> "alias"']
    path=scorecard.write_report(r,tmp_path/'preview')
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        page=browser.new_page(viewport={'width':1280,'height':900})
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(path.as_uri(),wait_until='load')
        chart=page.locator('#efficiency-context');picker=page.locator('#efficiency-team-picker')
        search=picker.locator('input');results=picker.locator('.chart-team-results')
        coords={split:{n['id']:n['xy'] for n in page.locator('#scatter-'+split+' circle').evaluate_all('nodes=>nodes.map(n=>({id:n.dataset.teamId,xy:[n.getAttribute("cx"),n.getAttribute("cy")]}))')} for split in ['all','wins','losses']}
        search.fill('CAFE comparison alias');expect(results.locator('button')).to_have_count(1)
        search.press('ArrowDown');page.keyboard.press('Enter')
        expect(picker.get_by_role('button',name='Remove '+first['team'],exact=True)).to_be_visible()
        search.fill(str(second['team_id']));results.locator(f'button[data-team-id="{second["team_id"]}"]').click()
        for split,label in [('wins','Wins'),('losses','Losses'),('all','All games')]:
            chart.get_by_role('button',name=label,exact=True).click()
            panel=page.locator('#scatter-'+split)
            colors=[]
            for team in [first,second]:
                node=panel.locator(f'circle[data-team-id="{team["team_id"]}"]')
                if str(team['team_id']) not in coords[split]:
                    expect(node).to_have_count(0)
                    expect(picker.locator('[role=status]')).to_contain_text(team['team'])
                    expect(picker.locator('[role=status]')).to_contain_text('no usable games')
                    continue
                expect(node).to_be_visible();expect(node).to_have_attribute('data-highlighted','true')
                colors.append(node.get_attribute('fill'))
                expect(panel.locator(f'text[data-label-team-id="{team["team_id"]}"]')).to_have_text(team['team'])
                node.hover();expect(page.get_by_role('tooltip')).to_contain_text(team['team'])
                expect(page.get_by_role('tooltip')).to_contain_text('games')
            assert len(set(colors))==len(colors) and '#b71936' not in colors
            expect(panel.locator('circle[data-team-id="392"]')).to_have_attribute('fill','#b71936')
            after={n['id']:n['xy'] for n in panel.locator('circle').evaluate_all('nodes=>nodes.map(n=>({id:n.dataset.teamId,xy:[n.getAttribute("cx"),n.getAttribute("cy")]}))')}
            assert after==coords[split]
        # Selections, colors, removal, and clearing stay in sync in both directions.
        shooting=page.locator('#shooting-team-picker')
        expect(shooting.locator('[data-selected-team]')).to_have_count(2)
        for team in [first,second]:
            a=page.locator(f'#scatter-all circle[data-team-id="{team["team_id"]}"]')
            b=page.locator(f'#shooting-cohort-national circle[data-team-id="{team["team_id"]}"]')
            assert a.get_attribute('fill')==b.get_attribute('fill')
        page.locator('#shooting-team-search').fill(first['team'])
        expect(page.locator(f'#shooting-team-results button[data-team-id="{first["team_id"]}"]')).to_have_count(0)
        shooting.get_by_role('button',name='Remove '+first['team'],exact=True).click()
        expect(picker.locator('[data-selected-team]')).to_have_count(1)
        expect(page.locator('#scatter-all circle[data-team-id="83"]')).to_have_attribute('fill','#8997a6')
        page.locator('#shooting-team-search').fill(first['team'])
        page.locator(f'#shooting-team-results button[data-team-id="{first["team_id"]}"]').click()
        expect(picker.locator('[data-selected-team]')).to_have_count(2)
        expect(page.locator('#scatter-all circle[data-team-id="83"]')).to_have_attribute('data-highlighted','true')
        picker.get_by_role('button',name='Clear added teams',exact=True).click()
        expect(picker.locator('[data-selected-team]')).to_have_count(0)
        expect(shooting.locator('[data-selected-team]')).to_have_count(0)
        for split in ['all','wins','losses']:
            panel=page.locator('#scatter-'+split)
            expect(panel.locator('.shooting-comparison-label')).to_have_count(0)
            for node in panel.locator('circle').all():
                assert node.get_attribute('fill')==node.get_attribute('data-base-fill')
                assert node.get_attribute('r')==node.get_attribute('data-base-radius')
        search.fill('not a real team xyz');expect(results).to_contain_text('No additional matching teams')
        search.press('Escape');expect(results).to_be_hidden()
        assert not errors,errors
        touch=browser.new_context(viewport={'width':390,'height':844},has_touch=True,is_mobile=True)
        mobile=touch.new_page();mobile.goto(path.as_uri(),wait_until='load')
        mobile.locator('#efficiency-team-search').fill(first['team'])
        mobile.locator(f'#efficiency-team-results button[data-team-id="{first["team_id"]}"]').tap()
        expect(mobile.locator('#scatter-all circle[data-team-id="83"]')).to_have_attribute('data-highlighted','true')
        expect(mobile.locator('#shooting-cohort-national circle[data-team-id="83"]')).to_have_attribute('data-highlighted','true')
        assert mobile.evaluate('document.documentElement.scrollWidth<=innerWidth')
        mobile.locator('#efficiency-context').get_by_role('button',name='Wins',exact=True).tap()
        expect(mobile.locator('#efficiency-team-status')).to_contain_text('no usable games')
        touch.close();browser.close()


def test_shared_search_includes_teams_with_data_in_only_one_chart(archive,tmp_path):
    from playwright.sync_api import sync_playwright,expect
    r=build(archive,min_games=1)
    shooting=r['shooting_analysis']['distribution']
    shooting['points']=[p for p in shooting['points'] if p['team_id']!=83]
    for split in r['scatter_splits']:
        r['scatter_splits'][split]=[p for p in r['scatter_splits'][split] if p['team_id']!=17]
    r['scatter']=r['scatter_splits']['all']
    path=scorecard.write_report(r,tmp_path/'preview')
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True);page=browser.new_page()
        page.goto(path.as_uri(),wait_until='load')
        efficiency=page.locator('#efficiency-team-picker');shooting=page.locator('#shooting-team-picker')
        efficiency.locator('input').fill('Alcorn State')
        efficiency.locator('button[data-team-id="17"]').click()
        expect(efficiency.locator('[role=status]')).to_contain_text('no usable games): Alcorn State')
        expect(page.locator('#shooting-cohort-national circle[data-team-id="17"]')).to_have_attribute('data-highlighted','true')
        shooting.locator('input').fill('Bucknell');shooting.locator('button[data-team-id="83"]').click()
        expect(shooting.locator('[role=status]')).to_contain_text('no shooting data): Bucknell')
        expect(page.locator('#scatter-all circle[data-team-id="83"]')).to_have_attribute('data-highlighted','true')
        for picker in [efficiency,shooting]:expect(picker.locator('[data-selected-team]')).to_have_count(2)
        color=page.locator('#shooting-cohort-national circle[data-team-id="17"]').get_attribute('fill')
        efficiency.get_by_role('button',name='Remove Bucknell',exact=True).click()
        expect(shooting.locator('[data-selected-team]')).to_have_count(1)
        expect(page.locator('#shooting-cohort-national circle[data-team-id="17"]')).to_have_attribute('fill',color)
        shooting.get_by_role('button',name='Clear added teams',exact=True).click()
        expect(page.locator('[data-selected-team]')).to_have_count(0)
        expect(page.locator('#scatter-all circle[data-team-id="392"]')).to_have_attribute('fill','#b71936')
        browser.close()
