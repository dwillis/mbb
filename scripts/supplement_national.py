"""Apply field-level ESPN supplements to the saved athletics roster export."""
from pathlib import Path
import csv,json,sqlite3
from collections import defaultdict
from mbb import teams,espn,csvio,db
from mbb.models import Player
from mbb.config import DB_PATH
season='2026-27';root=Path('ncaa/runs')/season
selected={t['ncaa_id']:t for t in teams.select(teams.load(),division='I',season=season)}
report=json.loads((root/'rosters.report.json').read_text());sources={r['team_id']:r for r in report}
with sqlite3.connect(DB_PATH) as connection:
 ids={(r[0],r[1]):r[2] for r in connection.execute('SELECT team_id,name,player_id FROM rosters WHERE season=?',[season])}
with open(f'ncaa/rosters/rosters_{season}.csv') as f:rows=list(csv.DictReader(f))
by_team=defaultdict(list)
for row in rows:
 row['team_id']=int(row['team_id']);row['year']=row.pop('academic_year');row['player_id']=ids.get((row['team_id'],row['name']))
 by_team[row['team_id']].append(Player(**row))
for inst,players in by_team.items():
 t=selected[inst];path=root/'sources/rosters'/f"{t['espn_id']}.json"
 if sources[inst]['source']=='athletics' and path.exists():
  fallback=espn.parse_roster(json.loads(path.read_text()),t,season)
  sources[inst]['espn_supplement_fields']=espn.supplement_missing(players,fallback)
 if inst==275:sources[inst]['athletics_error']='Local clients receive an Incapsula challenge page; official URL confirmed by web retrieval'
players=[p for group in by_team.values() for p in group]
csvio.write_entities(players,'player',f'ncaa/rosters/rosters_{season}.csv')
db.upsert_entities(db.open_db(DB_PATH),'player',players,season)
(root/'rosters.report.json').write_text(json.dumps(sorted(sources.values(),key=lambda r:r['team']),indent=2)+'\n')
print('Supplemented teams',sum(bool(r.get('espn_supplement_fields')) for r in sources.values()))
