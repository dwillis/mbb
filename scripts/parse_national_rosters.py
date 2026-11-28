from pathlib import Path
from concurrent.futures import ThreadPoolExecutor,as_completed
import json
from mbb import teams,rosters,csvio,espn,db
from mbb.config import TeamConfig,DB_PATH
season='2026-27'
root=Path('ncaa/runs')/season
selected=teams.select(teams.load(),division='I',season=season)
TeamConfig.configure(selected)

def job(t):
 report={'team_id':t['ncaa_id'],'team':t['team'],'url_status':t.get('status')}
 athletes=[]
 if t.get('status')=='verified':
  try:
   html=(Path('ncaa/cache/pages')/season/f"{t['ncaa_id']}.html").read_text()
   athletes=rosters.parse_snapshot(html,t,season)
   if not 5<=len(athletes)<=40:raise ValueError(f'Implausible athletics roster count: {len(athletes)}')
   report.update(source='athletics',source_url=t['roster_url'],status='ok')
  except Exception as exc:report['athletics_error']=str(exc);athletes=[]
 if not athletes:
  try:
   athletes,url=espn.roster(t,season,root/'sources/rosters')
   report.update(source='espn',source_url=url,status='ok')
  except Exception as exc:report.update(status='error',error=str(exc))
 if report.get('source')=='athletics' and (root/'sources/rosters'/f"{t['espn_id']}.json").exists():
  fallback=espn.parse_roster(json.loads((root/'sources/rosters'/f"{t['espn_id']}.json").read_text()),t,season)
  report['espn_supplement_fields']=espn.supplement_missing(athletes,fallback)
 report['players']=len(athletes)
 return report,athletes
report=[];all_players=[]
with ThreadPoolExecutor(max_workers=8) as pool:
 futures=[pool.submit(job,t) for t in selected]
 for n,f in enumerate(as_completed(futures),1):
  r,players=f.result();report.append(r);all_players.extend(players)
  print(n,r['team'],r.get('source'),r['players'],flush=True)
(root/'rosters.report.json').write_text(json.dumps(report,indent=2)+'\n')
csvio.write_entities(all_players,'player',f'ncaa/rosters/rosters_{season}.csv')
db.upsert_entities(db.open_db(DB_PATH),'player',all_players,season)
print('total',len(all_players),'teams',len(report),'athletics',sum(r.get('source')=='athletics' for r in report),flush=True)
