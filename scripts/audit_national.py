"""Audit the saved national collection and generate coverage.csv and summary.json."""
from collections import Counter,defaultdict
from datetime import datetime,timezone
from pathlib import Path
import csv,json,sqlite3
from mbb import teams,espn
from mbb.membership import normalize

season='2026-27';root=Path('ncaa/runs')/season
selected=teams.select(teams.load(),division='I',season=season)
rosters=json.loads((root/'rosters.report.json').read_text());games=json.loads((root/'espn_games.report.json').read_text())
ids={t['ncaa_id'] for t in selected}
assert len(ids)==365
assert {r['team_id'] for r in rosters}==ids and {r['team_id'] for r in games}==ids
assert all(r['status']=='ok' for r in rosters)
assert not any(r.get('failed') or r.get('error') for r in games)
with open(f'ncaa/rosters/rosters_{season}.csv') as f:players=list(csv.DictReader(f))
assert {int(p['team_id']) for p in players}==ids
assert len({(p['team_id'],p['name']) for p in players})==len(players)
by_team=defaultdict(list)
for p in players:
 assert p['season']==season and p['name'].strip()
 by_team[int(p['team_id'])].append(p)
assert all(len(by_team[r['team_id']])==r['players'] for r in rosters)
with sqlite3.connect('ncaa/rosters/rosters.db') as conn:
 count=conn.execute('SELECT count(*) FROM rosters WHERE season=?',[season]).fetchone()[0]
 assert count==len(players)
flat=json.loads((root/'sources/espn.json').read_text())['sports'][0]['leagues'][0]['teams']
assert {str(t['team']['id']) for t in flat}=={str(t['espn_id']) for t in selected}
events={}
for p in (root/'sources/schedules').glob('*.json'):
 for event in json.loads(p.read_text()).get('events',[]):
  if event['competitions'][0].get('status',{}).get('type',{}).get('completed'):events[event['id']]=event
paths={path for r in games for path in r['files']}
assert {Path(path).stem for path in paths}==set(events)
no_plays=[]
for path in sorted(paths):
 data=json.loads(Path(path).read_text())
 assert espn.valid_summary(data,events[Path(path).stem],season),path
 if not data.get('plays'):no_plays.append({'event_id':Path(path).stem,'name':events[Path(path).stem]['name']})
qa=[]
for t in selected:
 p=root/'sources/rosters'/f"{t['espn_id']}.json"
 if not p.exists():continue
 expected=espn.parse_roster(json.loads(p.read_text()),t,season)
 actual={normalize(r['name']):r for r in by_team[t['ncaa_id']]};other={normalize(r.name):r for r in expected}
 common=actual.keys()&other.keys();overlap=len(common)/min(len(actual),len(other))
 assert overlap>=.8,(t['team'],overlap)
 jersey=[{'name':actual[n]['name'],'athletics':actual[n]['jersey'],'espn':other[n].jersey} for n in common if actual[n]['jersey'].lstrip('0')!=other[n].jersey.lstrip('0')]
 if jersey or actual.keys()!=other.keys():
  qa.append({'team_id':t['ncaa_id'],'team':t['team'],'name_overlap':round(overlap,3),'athletics_only':sorted(actual.keys()-other.keys()),'espn_only':sorted(other.keys()-actual.keys()),'jersey_differences':jersey})
(root/'roster_source_comparison.json').write_text(json.dumps(qa,indent=2,ensure_ascii=False)+'\n')
r_by={r['team_id']:r for r in rosters};g_by={r['team_id']:r for r in games}
coverage=[]
for t in selected:
 r=r_by[t['ncaa_id']];g=g_by[t['ncaa_id']]
 coverage.append({'ncaa_id':t['ncaa_id'],'team':t['team'],'conference':t['conference'],'espn_id':t['espn_id'],
  'url_verified':t['status']=='verified','url_verification_method':t.get('verification_method','http'),
  'local_access':t.get('fetch_status','available'),'roster_url':t['roster_url'],
  'roster_source':r['source'],'roster_players':r['players'],'completed_games':g['completed'],
  'game_files':len(g['files']),'games_without_play_by_play':g['without_play_by_play'],'upcoming_games':g['upcoming'],
  'failures':g['failed']})
with (root/'coverage.csv').open('w',newline='') as f:
 w=csv.DictWriter(f,list(coverage[0]));w.writeheader();w.writerows(sorted(coverage,key=lambda r:r['team']))
summary={'season':season,'audit_at':datetime.now(timezone.utc).isoformat(),'membership_source':'ESPN men’s basketball Division I conference directory; NCAA statistics blocked with HTTP 403',
 'teams':len(selected),'verified_roster_urls':sum(t['status']=='verified' for t in selected),'url_verification_methods':dict(Counter(r['url_verification_method'] for r in coverage)),
 'offline_tests':29,'teams_with_espn_field_supplements':sum(bool(r.get('espn_supplement_fields')) for r in rosters),'teams_with_rosters':len(by_team),'roster_entries':len(players),'roster_sources':dict(Counter(r['source'] for r in rosters)),
 'teams_with_completed_game_data':sum(bool(g['files']) for g in games),'unique_completed_games':len(paths),
 'team_game_references':sum(len(g['files']) for g in games),'games_without_play_by_play':no_plays,
 'upcoming_team_game_references':sum(g['upcoming'] for g in games),'fetch_failures':sum(g['failed'] for g in games),
 'roster_qa':'Every comparable team had at least 80% name overlap with ESPN. Source differences retained in roster_source_comparison.json; athletics fields take precedence.',
 'local_access_exceptions':['Harvard: URL confirmed through official page web retrieval; local clients receive a challenge page. ESPN roster fallback used.']}
(root/'summary.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False)+'\n')
print(json.dumps(summary,indent=2,ensure_ascii=False))
