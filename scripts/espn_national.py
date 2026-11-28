"""Fetch national ESPN fallback snapshots and raw games. Run from repo root."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import json
from mbb import teams,espn,csvio
season='2026-27'
root=Path('ncaa/runs')/season
selected=teams.select(teams.load(),division='I',season=season)
report=[];players=[]
with ThreadPoolExecutor(max_workers=8) as pool:
 futures={pool.submit(espn.roster,t,season,root/'sources/rosters'):t for t in selected}
 for n,future in enumerate(as_completed(futures),1):
  t=futures[future]
  try:
   rows,url=future.result();players.extend(rows)
   report.append({'team_id':t['ncaa_id'],'team':t['team'],'source':'espn','source_url':url,'players':len(rows),'status':'ok'})
  except Exception as exc:report.append({'team_id':t['ncaa_id'],'team':t['team'],'source':'espn','status':'error','error':str(exc)})
  print('roster',n,len(selected),t['team'],report[-1]['status'],flush=True)
(root/'espn_rosters.report.json').write_text(json.dumps(report,indent=2)+'\n')
csvio.write_entities(players,'player',root/'espn_rosters.csv')
print('rosters complete',len(players),flush=True)
def progress(phase,done,total):
 if done%50==0 or done==total:print(phase,done,total,flush=True)
report=espn.collect_games(selected,season,root/'games',workers=10,cache_dir=root/'sources/schedules',on_team=progress)
(root/'espn_games.report.json').write_text(json.dumps(report,indent=2)+'\n')
print('game collection complete',flush=True)
