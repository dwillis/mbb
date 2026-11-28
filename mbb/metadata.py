"""Source-backed exhibition/venue metadata; unknown is never treated as False."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import json
import re
import requests
from bs4 import BeautifulSoup
from mbb.config import REPO_ROOT
from mbb.membership import normalize
from mbb.scrapers import NuxtDataScraper


def metadata_path(season):
    return REPO_ROOT/'ncaa/games'/f'metadata_{season}.json'


def key(date, a, b):
    return f'{date}|'+'|'.join(sorted([str(a),str(b)]))


def merge(first, second):
    """Keep higher-priority evidence, retaining conflicts for inspection."""
    out=dict(first)
    conflicts=list(first.get('conflicts',[]))
    for field in ['exhibition','neutral','home_id','conference_game']:
        value=second.get(field)
        if value is None:
            continue
        old=out.get(field)
        old_priority=out.get(field+'_priority',out.get('priority',0))
        priority=second.get(field+'_priority',second.get('priority',0))
        if old is not None and old!=value:
            conflicts.append(f'{field}: {old} vs {value}')
        if old is None or priority>old_priority:
            out[field]=value;out[field+'_priority']=priority
    for field in ['date','teams','completed']:
        if field in second:
            out[field]=second[field] if field!='completed' else bool(second[field] or out.get(field))
    out['sources']=sorted(set(out.get('sources',[])+second.get('sources',[])))
    out['conflicts']=sorted(set(conflicts))
    return out


def _resolve_name(name, manifest):
    name=re.sub(r'^#\d+\s*','',name or '')
    name=re.sub(r'\s*\((?:Exh\.?|Exhibition)\)','',name,flags=re.I)
    ids={i for i,t in manifest.items() if normalize(name) in
         {normalize(n) for n in [t.get('team',''),t.get('stats_name',''),*t.get('aliases',[])] if n}}
    return next(iter(ids)) if len(ids)==1 else None


def parse_official_schedule(html, team, season, manifest, source):
    """Sidearm Nuxt schedule records expose explicit R/S game type and H/A/N venue."""
    soup=BeautifulSoup(html,'html.parser')
    headings=' '.join(t.get_text(' ',strip=True) for t in soup.select('title,h1'))
    if season not in headings or 'basketball' not in headings.lower() or 'women' in headings.lower():
        raise ValueError('Official schedule does not confirm requested basketball season')
    node=soup.select_one('script#__NUXT_DATA__')
    if not node:
        raise ValueError('No supported schedule metadata payload')
    data=json.loads(node.string or node.get_text())
    resolve=NuxtDataScraper._resolve(data)
    records=[]
    for index,obj in enumerate(data):
        if not isinstance(obj,dict) or not all(k in obj for k in ['id','date','location_indicator','opponent','type']):
            continue
        item=resolve(index)
        opponent=item.get('opponent') or {}
        title=opponent.get('title') or opponent.get('name') or ''
        opp_id=_resolve_name(title,manifest)
        date=(item.get('date') or '')[:10]
        if not date or not opp_id:
            continue
        kind=item.get('type')
        exhibition=(kind in ['S','E']) if kind in ['R','S','E'] else None
        if re.search(r'\b(?:exh\.?|exhibition)\b',title,re.I):
            exhibition=True
        location=item.get('location_indicator')
        home_id=team['ncaa_id'] if location=='H' else (opp_id if location=='A' else None)
        record=dict(date=date,teams=sorted([team['ncaa_id'],opp_id]),exhibition=exhibition,
                    neutral=location=='N' if location in ['N','H','A'] else None,home_id=home_id,
                    conference_game=item.get('conference') if isinstance(item.get('conference'),bool) else None,
                    completed=item.get('status')=='O' or item.get('result') is not None,
                    priority=3,sources=[source],provider_key=f"{team['ncaa_id']}/{item['id']}")
        records.append(record)
    if not records:
        raise ValueError('No mapped games found in official schedule')
    return records


def parse_espn_schedule(data, manifest, season, source):
    if data.get('season',{}).get('year')!=int(season[:4])+1:
        raise ValueError('Schedule season mismatch')
    uid=data.get('team',{}).get('uid')
    if uid and '~l:41~' not in uid:
        raise ValueError('Schedule is not NCAA men’s basketball')
    by_espn={str(t['espn_id']):i for i,t in manifest.items() if t.get('espn_id')}
    records=[]
    for event in data.get('events',[]):
        if event.get('season',{}).get('year')!=int(season[:4])+1:
            continue
        comp=event.get('competitions',[{}])[0]
        participants=comp.get('competitors',[])
        ids=[by_espn.get(str(c.get('id') or c.get('team',{}).get('id'))) for c in participants]
        if len(ids)!=2 or None in ids:
            continue
        date=datetime.fromisoformat(event['date'].replace('Z','+00:00')).astimezone(ZoneInfo('America/New_York')).date().isoformat()
        # Do not infer regular season merely from absence of an exhibition flag.
        season_type=event.get('seasonType',{}).get('type')
        exhibition=False if season_type in [2,3] else None
        home=next((i for i,c in zip(ids,participants) if c.get('homeAway')=='home'),None)
        records.append(dict(date=date,teams=sorted(ids),exhibition=exhibition,
            neutral=comp.get('neutralSite') if isinstance(comp.get('neutralSite'),bool) else None,
            home_id=home,completed=comp.get('status',{}).get('type',{}).get('completed',False),
            priority=1,sources=[source],conference_game=comp.get('conferenceCompetition') if isinstance(comp.get('conferenceCompetition'),bool) else None))
    return records


class Metadata:
    def __init__(self,records=(),warnings=()):
        self.games={};self.providers={};self.warnings=list(warnings)
        for record in records:
            k=key(record['date'],*record['teams'])
            self.games[k]=merge(self.games.get(k,{}),record)
            if record.get('provider_key'):
                self.providers[record['provider_key']]=merge(self.providers.get(record['provider_key'],{}),record)

    def lookup(self,date,a,b,path=None):
        out=self.games.get(key(date,a,b),{}) if a is not None and b is not None else {}
        if path:
            folder=Path(path).parent.parent.name.split('-')[0]
            out=merge(out,self.providers.get(f'{folder}/{Path(path).stem}',{}))
        return out

    def expected(self,as_of,division_ids):
        result={i:set() for i in division_ids}
        for k,game in self.games.items():
            ids=game.get('teams',[])
            if (game.get('completed') and game.get('exhibition') is False and game.get('date','')<=as_of
                    and len(ids)==2 and all(i in division_ids for i in ids)):
                for i in ids:result[i].add(k)
        return result


def from_raw(data,source):
    game=data.get('data') if isinstance(data.get('data'),dict) else data.get('Game',{})
    is_wmt='data' in data
    def flag(*keys):
        return next((game[k] for k in keys if isinstance(game.get(k),bool)),None)
    return dict(exhibition=flag('is_exhibition') if is_wmt else flag('IsExhibition','Exhibition'),
                neutral=flag('neutral_site') if is_wmt else flag('IsNeutral','NeutralSite','IsNeutralSite'),
                conference_game=flag('conference_contest') if is_wmt else flag('IsConference'),
                priority=2,sources=[source])


def load_metadata(season,manifest,path=None):
    """Use the portable sidecar plus any locally saved source snapshots."""
    explicit_path=path is not None
    path=Path(path) if path else metadata_path(season)
    records=[];warnings=[]
    if path.exists():
        saved=json.loads(path.read_text())
        if saved.get('season')!=season:raise ValueError('Metadata sidecar season mismatch')
        records.extend(saved.get('records',[]));warnings.extend(saved.get('warnings',[]))
    if explicit_path:
        if not path.exists():raise FileNotFoundError(f'Metadata sidecar not found: {path}')
        return Metadata(records,warnings)
    schedule_dir=REPO_ROOT/'ncaa/runs'/season/'sources/schedules'
    for file in sorted(schedule_dir.glob('*.json')):
        try:
            records.extend(parse_espn_schedule(json.loads(file.read_text()),manifest,season,
                f'https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/teams/{file.stem}/schedule?season={int(season[:4])+1}'))
        except (ValueError,KeyError,TypeError):
            warnings.append(f'Invalid cached schedule: {file.name}')
    for file in sorted((REPO_ROOT/'ncaa/cache/schedules'/season).glob('*.html')):
        if file.stem.isdigit() and int(file.stem) in manifest:
            team=manifest[int(file.stem)]
            try:records.extend(parse_official_schedule(file.read_text(),team,season,manifest,team['url']+'/schedule/'+season))
            except ValueError:warnings.append(f'Unsupported cached official schedule: {team["team"]}')
    return Metadata(records,warnings)


def refresh_metadata(season,manifest,target_id,workers=8):
    """Refresh schedule labels only; game fetching continues to use Sidearm/WMT."""
    from mbb.espn import BASE
    records=[];warnings=[]
    existing=metadata_path(season)
    if existing.exists():records.extend(json.loads(existing.read_text()).get('records',[]))
    teams=[t for t in manifest.values() if t.get('division')=='I' and t.get('espn_id')]
    root=REPO_ROOT/'ncaa/runs'/season/'sources/schedules';root.mkdir(parents=True,exist_ok=True)
    def fetch(team):
        url=f"{BASE}/teams/{team['espn_id']}/schedule?season={int(season[:4])+1}"
        response=requests.get(url,timeout=30);response.raise_for_status();data=response.json()
        if str(data.get('team',{}).get('id'))!=str(team['espn_id']):raise ValueError('Wrong team schedule')
        result=parse_espn_schedule(data,manifest,season,url)
        (root/f"{team['espn_id']}.json").write_text(json.dumps(data))
        return result
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures={pool.submit(fetch,t):t for t in teams}
        for future in as_completed(futures):
            try:records.extend(future.result())
            except Exception as exc:warnings.append(f"{futures[future]['team']}: schedule refresh failed: {exc}")
    team=manifest[target_id]
    for suffix in [f'/schedule/{season}',f'/schedule/season/{season}/']:
        url=team['url'].rstrip('/')+suffix
        try:
            response=requests.get(url,timeout=30);response.raise_for_status()
            found=parse_official_schedule(response.text,team,season,manifest,url)
            records.extend(found)
            cache=REPO_ROOT/'ncaa/cache/schedules'/season/f'{target_id}.html'
            cache.parent.mkdir(parents=True,exist_ok=True);cache.write_text(response.text)
            break
        except (requests.RequestException,ValueError) as exc:
            warnings.append(f'{team["team"]}: {url}: {exc}')
    # Keep one record per source/provider/game; latest refreshed evidence wins.
    unique={ (r['date'],tuple(r['teams']),tuple(r.get('sources',[])),r.get('provider_key')):r for r in records}
    payload={'season':season,'refreshed_at':datetime.now(ZoneInfo('UTC')).isoformat(),
             'records':list(unique.values()),'warnings':warnings}
    existing.parent.mkdir(parents=True,exist_ok=True)
    temp=existing.with_suffix('.tmp');temp.write_text(json.dumps(payload,indent=2)+'\n');temp.replace(existing)
    return load_metadata(season,manifest)
