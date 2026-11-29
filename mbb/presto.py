"""Recover official PrestoSports box scores into the shared box-score schema.

The original HTML is preserved beside the recovery report. Provider and source
URL remain explicit; this is a normalized Presto export, not a Sidearm feed.
"""
import argparse,json,re
from datetime import datetime,date
from pathlib import Path
from urllib.parse import urljoin,urlsplit
from bs4 import BeautifulSoup
from mbb import teams
from mbb.games import resolve_game_data_dir,slugify,validate_season,valid_game_payload

FIELDS={'MIN':'Minutes','FGM-A':'Fgam','3PM-A':'Tpam','FTM-A':'Ftma','OREB':'OffensiveRebounds','DREB':'DefensiveRebounds','REB':'TotalRebounds','AST':'Assists','STL':'Steals','BLK':'Blocks','TO':'Turnovers','PF':'PersonalFouls','PTS':'Points'}

def parse_boxscore(html,url,season,manifest):
    validate_season(season)
    if f'/sports/mbkb/{season}/boxscores/' not in urlsplit(url).path:raise ValueError('Not a requested-season men’s box score')
    match=re.search(r'/boxscores/(\d{8})_',url)
    if not match:raise ValueError('Box score has no date')
    played=datetime.strptime(match[1],'%Y%m%d').date()
    if not date(int(season[:4]),7,1)<=played<date(int(season[:4])+1,7,1):raise ValueError('Date outside season')
    soup=BeautifulSoup(html,'html.parser')
    line=next((t for t in soup.select('table') if t.select('td.score.total')),None)
    if line is None or not re.search(r'\bFinal\b',line.get_text()):raise ValueError('Box score is not final')
    scores=line.select('tr:has(td.score.total)')
    if len(scores)!=2:raise ValueError('Expected two teams')
    game=dict(Type='BasketballGame',Date=played.strftime('%m/%d/%Y'),IsComplete=True,PeriodsRegulation=2,Source=url)
    stats={}
    for side,kind,suffix,row in [('VisitingTeam','visitor','v',scores[0]),('HomeTeam','home','h',scores[1])]:
        block=soup.select_one(f'.stats-box[data-panel-for="team-label-boxscore-{suffix}"]')
        if block is None:raise ValueError('Missing full-game totals')
        name=block.select_one('.team-name').get_text(' ',strip=True)
        logo=soup.select_one(f'img.team-logo.{kind}[src*="/rpi/"]')
        code=re.search(r'/rpi/(\d+)/',logo['src']) if logo else None
        tid=int(code[1]) if code else None
        periods=[int(n.get_text(strip=True)) for n in row.select('td.score:not(.total)')]
        score=int(row.select_one('td.total').get_text(strip=True))
        game[side]=dict(Name=manifest[tid]['team'] if tid in manifest else name,FeedName=name,NcaaSchoolCode=tid,Score=score,PeriodScores=periods)
        headers=[n.get_text(' ',strip=True) for n in block.select('thead th')]
        def values(tr):
            cells=tr.find_all(['th','td'],recursive=False)
            if len(cells)!=len(headers):raise ValueError('Unexpected stat columns')
            return {FIELDS[h]:c.get_text(' ',strip=True) for h,c in zip(headers,cells) if h in FIELDS}
        total=block.select_one('tr.totals')
        if total is None:raise ValueError('No team total row')
        totals=values(total)
        fg,fga=map(int,totals['Fgam'].split('-'));th,tha=map(int,totals['Tpam'].split('-'));ft,fta=map(int,totals['Ftma'].split('-'))
        if not (0<=th<=fg<=fga and th<=tha<=fga and 0<=ft<=fta and 2*fg+th+ft==score and sum(periods)==score):raise ValueError('Source shooting or period totals disagree with score')
        players=[]
        for tr in block.select('tbody tr'):
            player=tr.select_one('.player-name');uni=tr.select_one('.uniform')
            if player and uni:
                v=values(tr);v.update(Name=player.get_text(' ',strip=True),Uni=uni.get_text(strip=True));players.append(v)
        stats[side]={'Totals':{'Values':totals},'PlayerGroups':{'Players':{'Values':players}}}
    plays=[]
    for period,table in enumerate(soup.select('table[role="presentation"]'),1):
        for row in table.select('tr.row'):
            clock=row.select_one('.time');texts=row.select('.play .text')
            if texts:plays.append(dict(Period=period,Clock=clock.get_text(strip=True) if clock else None,Text='; '.join(n.get_text(' ',strip=True) for n in texts)))
    return dict(Provider='PrestoSports',Schema='normalized-boxscore-v1',SourceURL=url,Game=game,Stats=stats,Plays=plays)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--team',type=int,required=True);p.add_argument('--season',required=True);p.add_argument('--schedule',required=True);p.add_argument('--as-of',required=True);p.add_argument('--report-dir',required=True);a=p.parse_args()
    validate_season(a.season);cutoff=date.fromisoformat(a.as_of)
    manifest={t['ncaa_id']:t for t in teams.load()};team=manifest[a.team]
    if urlsplit(a.schedule).hostname!=urlsplit(team['url']).hostname:raise ValueError('Schedule host differs from team directory')
    out=Path(a.report_dir);out.mkdir(parents=True,exist_ok=True);archive=resolve_game_data_dir()/slugify(team)/a.season;archive.mkdir(parents=True,exist_ok=True)
    from playwright.sync_api import sync_playwright
    result=[]
    with sync_playwright() as p:
        browser=p.chromium.launch();page=browser.new_page()
        page.goto(a.schedule,wait_until='domcontentloaded');page.wait_for_selector('a[href*="/boxscores/"]',timeout=30000)
        if a.season not in page.title():raise ValueError('Wrong schedule season')
        html=page.content();(out/'schedule.html').write_text(html)
        urls=sorted({urljoin(a.schedule,n['href']) for n in BeautifulSoup(html,'html.parser').select('a[href*="/boxscores/"]')})
        for url in urls:
            m=re.search(r'/boxscores/(\d{8})_([^/.]+)\.xml',url)
            if not m or datetime.strptime(m[1],'%Y%m%d').date()>cutoff or urlsplit(url).hostname!=urlsplit(a.schedule).hostname:continue
            key='presto-'+m[1]+'-'+m[2];path=archive/(key+'.json')
            if path.exists():result.append(dict(url=url,status='skipped',file=str(path)));continue
            try:
                page.goto(url,wait_until='domcontentloaded');page.wait_for_selector('.stats-box[data-panel-for="team-label-boxscore-h"]',timeout=30000)
                html=page.content();(out/(key+'.html')).write_text(html)
                data=parse_boxscore(html,url,a.season,manifest)
                if not valid_game_payload(data,team,a.season):raise ValueError('Participant validation failed')
                path.write_text(json.dumps(data,indent=2)+'\n');result.append(dict(url=url,status='saved',file=str(path)))
                print(key,'saved',flush=True)
            except Exception as exc:result.append(dict(url=url,status='failed',error=str(exc)));print(key,str(exc),flush=True)
        browser.close()
    (out/'report.json').write_text(json.dumps(result,indent=2)+'\n')
    return int(any(r['status']=='failed' for r in result))

if __name__=='__main__':raise SystemExit(main())
