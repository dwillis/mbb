"""Build a portable, static publication from saved scorecard snapshots."""
import copy
from datetime import date,datetime,timezone
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import unicodedata
from urllib.parse import unquote,urlsplit
from zipfile import ZipFile,ZIP_DEFLATED

from bs4 import BeautifulSoup

from mbb import scorecard
from mbb.games import validate_season


def slug(value):
    value=unicodedata.normalize('NFKD',value).encode('ascii','ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+','-',value).strip('-')


def local_reference(value):
    """Keep archive provenance, without publishing a workstation path."""
    parts=Path(unquote(urlsplit(value).path if value.startswith('file:') else value)).parts
    if len(parts)>=3 and re.fullmatch(r'\d{4}-\d{2}',parts[-2]) and parts[-1].endswith('.json'):
        return 'archive:'+('/'.join(parts[-3:]))
    return 'local-reference'


def public_report(report):
    def clean(value):
        if isinstance(value,dict):
            return {k:clean(v) for k,v in value.items() if k not in {'archive_summary','full_report_url'}}
        if isinstance(value,list):return [clean(v) for v in value]
        if isinstance(value,str):
            value=re.sub(r'file://[^\s"<>]+',lambda m:local_reference(m[0]),value)
            value=re.sub(r'(?<!\S)/(?:Users|home|private|tmp)/[^\s"<>]+',lambda m:local_reference(m[0]),value)
        return value
    return clean(copy.deepcopy(report))


def descriptors(source_dir,season):
    validate_season(season)
    root=Path(source_dir)/season
    paths=sorted(root.rglob('scorecard.json'))
    if not paths:raise ValueError(f'No scorecard snapshots found under {root}')
    items=[];routes=set()
    for path in paths:
        r=public_report(json.loads(path.read_text()))
        if r['season']!=season:raise ValueError(f'Season mismatch in {path}')
        date.fromisoformat(r['as_of'])
        team_slug=slug(r['team'])
        if not team_slug:raise ValueError(f'Team name has no usable URL: {path}')
        exclusions=r.get('analysis_exclusions',[])
        variant=scorecard.variant_directory(r) if exclusions else ''
        route=f'{season}/{team_slug}'+('/'+variant if variant else '')
        if route in routes:raise ValueError(f'Duplicate scorecard URL: {route}')
        routes.add(route)
        items.append(dict(report=r,route=route,variant=variant,label=r.get('analysis_label') or 'Full scorecard'))
    full={item['report']['team_id']:item for item in items if not item['variant']}
    for item in items:
        r=item['report'];base=full.get(r['team_id'])
        if not base:raise ValueError(f'A full scorecard is required for {r["team"]}')
        if r['as_of']!=base['report']['as_of']:raise ValueError(f'Full and sensitivity cutoffs differ for {r["team"]}')
        item['full_route']=base['route']
        item['excluded_dates']=sorted(g['date'] for g in r.get('analysis_exclusions',[]))
    return sorted(items,key=lambda item:(item['report']['team'],bool(item['variant']),item['route']))


# URLs published before views were named by game date, mapped to their current view.
LEGACY_ROUTES={'2026-27/maryland/without-alcorn-state':'2026-27/maryland/without-2026-11-16-alcorn-state'}


def legacy_routes(items):
    routes={item['route'] for item in items}
    return {old:new for old,new in LEGACY_ROUTES.items() if new in routes and old not in routes}


def write_json(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False)+'\n')


def check_destination(destination,source,marker):
    out=Path(destination).absolute();src=Path(source).resolve()
    if out.is_symlink():raise ValueError('Output directory cannot be a symbolic link')
    out=out.resolve()
    if out==src or out in src.parents or src in out.parents:
        raise ValueError('Source and output directories must be separate')
    if out.exists():
        owned=False
        if out.is_dir() and (out/marker).is_file():
            try:owned=json.loads((out/marker).read_text()).get('generator')=='mbb-publication-v1'
            except (ValueError,AttributeError):pass
        if not out.is_dir() or (any(out.iterdir()) and not owned):
            raise ValueError(f'Refusing to replace an unrecognized output directory: {out}')
    out.parent.mkdir(parents=True,exist_ok=True)
    return out


def install_tree(stage,out):
    if out.exists():shutil.rmtree(out)
    shutil.move(str(stage),out)


def snapshot(source_dir,out_dir,season):
    """Save only publication inputs; no archive access is needed to rebuild."""
    items=descriptors(source_dir,season)
    # Each season is replaced as a unit; other seasons remain untouched.
    out=check_destination(Path(out_dir)/season,source_dir,'.mbb-snapshots.json')
    captured=datetime.now(timezone.utc).isoformat(timespec='seconds')
    with tempfile.TemporaryDirectory(dir=out.parent,prefix='.mbb-snapshot-') as temp:
        stage=Path(temp)/'content';stage.mkdir()
        for item in items:
            r=item['report'];r['publication_snapshot_at']=captured
            write_json(stage/Path(item['route']).relative_to(season)/'scorecard.json',r)
        write_json(stage/'.mbb-snapshots.json',dict(generator='mbb-publication-v1',season=season,captured_at=captured,reports=len(items)))
        install_tree(stage,out)
    return out


def relative_url(from_route,to_path):
    return os.path.relpath(to_path,from_route or '.').replace(os.sep,'/')


def validate_site(root):
    """Check every internal link, download, fragment, and asset before deployment."""
    root=Path(root).resolve();checked=0
    for path in sorted(root.rglob('*.html')):
        html=path.read_text()
        if re.search(r'file:/{1,3}|/(?:Users|home)/',html):raise ValueError(f'Local path in {path}')
        dom=BeautifulSoup(html,'html.parser')
        for node in dom.select('[href],[src]'):
            value=node.get('href',node.get('src',''));url=urlsplit(value)
            if url.scheme in {'https','http','mailto'}:continue
            if url.scheme or url.netloc or url.path.startswith('/'):
                raise ValueError(f'Nonportable link in {path}: {value}')
            dest=(path.parent/unquote(url.path)).resolve() if url.path else path
            if root not in dest.parents and dest!=root:raise ValueError(f'Link escapes site: {value}')
            if dest.is_dir():dest=dest/'index.html'
            if not dest.is_file():raise ValueError(f'Broken link in {path}: {value}')
            if url.fragment and dest.suffix=='.html':
                target=dom if dest==path else BeautifulSoup(dest.read_text(),'html.parser')
                if not target.find(id=unquote(url.fragment)):raise ValueError(f'Missing fragment in {path}: {value}')
            checked+=1
    return checked


def build(source_dir,out_dir,season):
    from mbb import site_report as view
    items=descriptors(source_dir,season)
    out=check_destination(out_dir,source_dir,'build-info.json')
    built=datetime.now(timezone.utc).isoformat(timespec='seconds')
    with tempfile.TemporaryDirectory(dir=out.parent,prefix='.mbb-site-') as temp:
        stage=Path(temp)/'content';stage.mkdir()
        (stage/'assets').mkdir()
        (stage/'assets/site.css').write_text(view.CSS)
        (stage/'assets/site.js').write_text(view.JS)
        for item in items:
            r=copy.deepcopy(item['report']);route=item['route'];folder=stage/route
            if item['variant']:r['full_report_url']=relative_url(route,item['full_route']+'/index.html')
            report_path=scorecard.write_report(r,folder)
            html=report_path.read_text().replace('<main>',view.report_navigation(item,items)+'<main>',1)
            (folder/'index.html').write_text(html);report_path.unlink()
            downloads=sorted(folder.glob('*.csv'))+[folder/'scorecard.json']
            with ZipFile(folder/'downloads.zip','w',ZIP_DEFLATED) as bundle:
                for file in downloads:bundle.write(file,file.name)
            item['downloads']=[p.name for p in downloads]
        for route,target in legacy_routes(items).items():
            path=stage/route/'index.html';path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(view.redirect(relative_url(route,target+'/index.html')))
        pages={'index.html':view.home(items,season),'coverage/index.html':view.coverage(items,season,built),
               'downloads/index.html':view.downloads(items,season)}
        for name,html in pages.items():
            path=stage/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(html)
        write_json(stage/'site-index.json',[dict(team=i['report']['team'],team_id=i['report']['team_id'],
            season=season,as_of=i['report']['as_of'],label=i['label'],url=i['route']+'/index.html') for i in items])
        write_json(stage/'build-info.json',dict(generator='mbb-publication-v1',season=season,built_at=built,reports=len(items),
            data_through=max(i['report']['as_of'] for i in items)))
        (stage/'.nojekyll').touch()
        checked=validate_site(stage)
        install_tree(stage,out)
    return dict(directory=out,reports=len(items),links_checked=checked)
