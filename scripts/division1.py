"""Resumable national collection. Run from the repository root."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from pathlib import Path
from mbb import teams

p=argparse.ArgumentParser()
p.add_argument('action',choices=['verify'])
p.add_argument('--season',default='2026-27')
p.add_argument('--workers',type=int,default=8)
p.add_argument('--retry',action='store_true')
a=p.parse_args()
data=teams.load()
chosen=teams.select(data,division='I',season=a.season)
if a.retry:chosen=[t for t in chosen if t.get('status')!='verified']
print(f'{len(chosen)} teams selected',flush=True)
by_id={t['ncaa_id']:t for t in data}
with ThreadPoolExecutor(max_workers=a.workers) as pool:
 futures={pool.submit(teams.verify,t,a.season):t for t in chosen}
 for n,future in enumerate(as_completed(futures),1):
  t=futures[future]
  try:r=future.result()
  except Exception as exc:r=dict(t,status='unverified',verification_error=str(exc))
  by_id[t['ncaa_id']]=r
  teams.save(list(by_id.values()))
  print(n,t['ncaa_id'],t['team'],r['status'],r.get('scraper',{}).get('type',''),flush=True)
report=[{k:t.get(k) for k in ['ncaa_id','team','url','status','roster_url','verification_error']} for t in by_id.values() if t.get('memberships',{}).get(a.season,{}).get('division')=='I']
path=Path('ncaa/runs')/a.season/'verification.report.json';path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(report,indent=2)+'\n')
