"""Refresh WMT records from rendered season fields in the saved national snapshots."""
from pathlib import Path
import csv,json
from bs4 import BeautifulSoup
from mbb import teams,rosters,csvio,db
from mbb.config import DB_PATH
season='2026-27';root=Path('ncaa/runs')/season
selected=teams.select(teams.load(),division='I',season=season)
path=Path(f'ncaa/rosters/rosters_{season}.csv')
with path.open() as f:
 reader=csv.DictReader(f);fields=reader.fieldnames;rows=list(reader)
report=json.loads((root/'rosters.report.json').read_text());by_id={r['team_id']:r for r in report}
updates={};players=[]
for t in selected:
 cache=Path('ncaa/cache/pages')/season/f"{t['ncaa_id']}.html"
 if not cache.exists() or t.get('scraper',{}).get('type') not in ['nuxt_data','wmt_list']:continue
 parsed=rosters.parse_rendered_wmt(BeautifulSoup(cache.read_text(),'html.parser'),t,season)
 if not parsed:continue
 if not 5<=len(parsed)<=40:raise ValueError(f"Invalid rendered count {t['team']} {len(parsed)}")
 updates[t['ncaa_id']]=[csvio.normalize_row(p,'player') for p in parsed];players.extend(parsed)
 by_id[t['ncaa_id']]={'team_id':t['ncaa_id'],'team':t['team'],'url_status':'verified','source':'athletics','source_url':t['roster_url'],'status':'ok','players':len(parsed),'parser':'rendered WMT season fields'}
 print(t['team'],len(parsed),flush=True)
rows=[r for r in rows if int(r['team_id']) not in updates]
rows.extend(r for entries in updates.values() for r in entries)
with path.open('w',newline='') as f:
 writer=csv.DictWriter(f,fields,extrasaction='ignore');writer.writeheader();writer.writerows(rows)
(root/'rosters.report.json').write_text(json.dumps(sorted(by_id.values(),key=lambda r:r['team']),indent=2)+'\n')
db.upsert_entities(db.open_db(DB_PATH),'player',players,season)
print('updated',len(updates),'teams; total roster entries',len(rows))
