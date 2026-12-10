"""MBB team directory, rosters and raw game downloads."""
import argparse
import csv
import json
import logging
import shutil
import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from mbb import teams, csvio, db, rosters, espn, logs
from mbb.config import TEAMS_FILE, DB_PATH, GAMES_DIR, TeamConfig, resolve_output_dir
from mbb.games import GameScraper, validate_season


def write_report(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows, indent=2, default=str) + '\n')


def selected(args, verified=False):
    result = teams.select(teams.load(args.teams_file), args.teams, args.division,
                          getattr(args, 'season', None), verified)
    if not result:
        raise ValueError('No matching teams. Run teams verify for this season first.')
    TeamConfig.configure(result)
    return result


def run(args):
    if args.command == 'site':
        from mbb import site
        root=GAMES_DIR.parent.parent
        if args.action == 'snapshot':
            out=site.snapshot(args.source_dir or GAMES_DIR/'scorecards',args.out_dir or root/'site-data',args.season)
            print(f'Publication snapshots: {out}')
        else:
            result=site.build(args.source_dir or root/'site-data',args.out_dir or root/'_site',args.season)
            print(f"Built {result['reports']} scorecards; checked {result['links_checked']} links; {result['directory']}/index.html")
        return 0
    if args.command == 'logs':
        return cmd_logs(args)
    if args.command == 'scorecard':
        return cmd_scorecard(args)
    if args.command == 'players':
        return cmd_players(args)
    if args.command == 'teams':
        data = teams.load(args.teams_file)
        if args.action == 'sync':
            from mbb.membership import sync_espn
            if args.source == 'espn':
                if args.division not in (None, 'I'):
                    raise ValueError('ESPN membership covers Division I only')
                data, count = sync_espn(data, args.season)
            else:
                try:
                    data, count = teams.sync_ncaa(data, args.season, [args.division] if args.division else ['I', 'II', 'III'])
                except Exception as exc:
                    if args.source != 'auto' or args.division != 'I':
                        raise
                    print(f'NCAA unavailable ({exc}); using ESPN Division I membership', file=sys.stderr)
                    data, count = sync_espn(data, args.season)
            teams.save(data, args.teams_file)
            print(f'Updated {count} season memberships', file=sys.stderr)
            return 0
        chosen = teams.select(data, args.teams, args.division, args.season)
        if args.limit:
            chosen = chosen[:args.limit]
        if not chosen:
            raise ValueError('No matching teams')
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            results = list(pool.map(lambda t: teams.verify(t, args.season), chosen))
        updates = {t['ncaa_id']: t for t in results}
        teams.save([updates.get(t['ncaa_id'], t) for t in data], args.teams_file)
        for t in results:
            print(f"{t['ncaa_id']} {t['team']}: {t['status']} {t.get('verification_error', '')}", file=sys.stderr)
        return 0 if all(t['status'] == 'verified' for t in results) else 1
    if args.command == 'list-teams':
        data = selected(args)
        if args.verified:
            data = (teams.select(data, season=args.season, verified=True) if args.season
                    else [t for t in data if t.get('verifications') or t.get('status') == 'verified'])
        if args.format == 'json':
            print(json.dumps(data, indent=2))
        else:
            fields = ['ncaa_id', 'team', 'division', 'conference', 'url', 'status', 'verification_season']
            w = csv.DictWriter(sys.stdout, fields, extrasaction='ignore')
            w.writeheader()
            w.writerows(data)
        return 0
    if args.command in ('export', 'query'):
        if not Path(args.db).exists():
            raise ValueError(f'Database not found: {args.db}')
        database = sqlite3.connect(Path(args.db).resolve().as_uri() + '?mode=ro', uri=True)
        database.row_factory = sqlite3.Row
        database.execute('PRAGMA query_only=ON')
        if args.command == 'query':
            # Enforce read-only access at SQLite level, including WITH queries.
            database.execute('PRAGMA query_only=ON')
            rows = [dict(row) for row in database.execute(args.sql)]
            print(json.dumps(rows, indent=2, default=str))
        else:
            rows = [dict(row) for row in database.execute('SELECT * FROM rosters WHERE season = ?', [args.season])]
            if rows:
                path = Path(args.output or resolve_output_dir() / f'rosters_{args.season}.csv')
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open('w', newline='') as f:
                    w = csv.DictWriter(f, list(rows[0])); w.writeheader(); w.writerows(rows)
                print(path, file=sys.stderr)
        return 0
    if args.command == 'games' and args.source == 'auto':
        args.source = 'athletics'
    data = selected(args, verified=args.source == 'athletics')
    if args.source != 'athletics':
        data = [t for t in data if (t.get('espn_id') and t.get('memberships', {}).get(args.season, {}).get('division') == 'I') or
                (args.source == 'auto' and args.season in t.get('verifications', {})) or
                (args.source == 'auto' and t.get('status') == 'verified' and t.get('verification_season') == args.season)]
        data = [dict(t, **t['verifications'][args.season]) if args.season in t.get('verifications', {}) else t for t in data]
        TeamConfig.configure(data)
    if not data:
        raise ValueError('No teams with verified athletics pages or season-specific ESPN membership')
    # An explicit request must not silently lose unverified teams.
    if args.teams and len(data) != len(set(args.teams)):
        raise ValueError('Some requested teams are unverified for this season. Run teams verify first.')
    if args.command == 'scrape':
        def job(team):
            try:
                players = []
                if args.source != 'espn' and args.season in team.get('verifications', {args.season: {}} if team.get('status') == 'verified' else {}):
                    try:
                        players = rosters.fetch(team, args.season, args.use_playwright)
                        if not 5 <= len(players) <= 40:
                            raise ValueError(f'Implausible roster count: {len(players)}')
                        team['_roster_source'] = 'athletics'
                        team['_roster_url'] = team.get('roster_url', team['url'])
                    except Exception as exc:
                        team['_athletics_error'] = str(exc)
                        if args.source == 'athletics' or not team.get('espn_id'):
                            raise
                        players = []
                if not players and args.source != 'athletics' and team.get('espn_id'):
                    players, url = espn.roster(team, args.season)
                    team['_roster_source'], team['_roster_url'] = 'espn', url
                if team.get('_roster_source') == 'athletics' and team.get('espn_id') and args.source == 'auto' and any(not getattr(p,f) for p in players for f in ['jersey','position','height','year']):
                    try:
                        fallback, _ = espn.roster(team, args.season)
                        team['_supplement_fields'] = espn.supplement_missing(players, fallback)
                    except Exception as exc:
                        team['_supplement_error'] = str(exc)
                return team, players, None if players else 'No players found'
            except Exception as exc:
                return team, [], str(exc)
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            results = list(pool.map(job, data))
        players = [p for _, rows, _ in results for p in rows]
        output = Path(args.output or resolve_output_dir(args.out_dir) / f'rosters_{args.season}'
                      f'{"_team_" + str(data[0]["ncaa_id"]) if len(data) == 1 else ""}.csv')
        if players:
            csvio.write_entities(players, 'player', output, csvio.build_team_state_map(data))
            if args.db:
                db.upsert_entities(db.open_db(args.db), 'player', players, args.season)
        report = [{'team_id': t['ncaa_id'], 'team': t['team'], 'players': len(p),
                   'status': 'error' if error else 'ok', 'error': error,
                   'source': t.get('_roster_source'), 'source_url': t.get('_roster_url'),
                   'athletics_error': t.get('_athletics_error'), 'espn_supplement_fields': t.get('_supplement_fields', {}),
                   'supplement_error': t.get('_supplement_error')} for t,p,error in results]
        write_report(args.report or output.with_suffix('.report.json'), report)
        print(f'{len(players)} players; {sum(bool(e) for _,_,e in results)} failed teams; {output}', file=sys.stderr)
        return 1 if any(e for _,_,e in results) else 0
    if args.command == 'games':
        if args.source == 'espn':
            from mbb.games import resolve_game_data_dir
            report = espn.collect_games(data, args.season, resolve_game_data_dir(args.data_dir), workers=args.workers)
            write_report(args.report or Path('ncaa/games') / f'games_{args.season}.report.json', report)
            print(f"{len(report)} teams; {sum(r.get('saved',0) for r in report)} saved team-game references; {sum(r.get('failed',0) for r in report)} failed", file=sys.stderr)
            return 1 if any(r.get('failed') or r.get('error') for r in report) else 0
        with GameScraper(data_dir=args.data_dir, workers=args.workers, headed=args.headed,
                         skip_existing=args.skip_existing) as scraper:
            outcomes = scraper.scrape_all(data, args.season)
        report = [dict(team_id=o.team_id, team=o.team, found=o.found, saved=o.saved,
                       skipped=o.skipped, failed=o.failed, unavailable=o.unavailable,
                       unavailable_refs=o.unavailable_refs, failed_refs=o.failed_refs, method=o.method, error=o.error,
                       files=[str(p) for p in o.files]) for o in outcomes]
        write_report(args.report or Path('ncaa/games') / f'games_{args.season}.report.json', report)
        for o in outcomes:
            print(f'{o.team}: {o.saved} saved, {o.skipped} skipped, {o.failed} failed, {o.unavailable} without play-by-play; {o.error or o.method}', file=sys.stderr)
        return 1 if any(o.error or o.failed or not o.found for o in outcomes) else 0



def cmd_logs(args):
    start = time.monotonic()
    try:
        rows, info = logs.build_game_logs(args.season, args.division,
            data_dir=args.data_dir, teams_file=args.teams_file)
    except (ValueError, FileNotFoundError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    output = Path(args.output) if args.output else Path(args.out_dir) / logs.output_name(args.season, args.division)
    logs.write_game_logs(rows, output)
    mins, secs = divmod(int(time.monotonic() - start), 60)
    lines = ['-' * 64, f'Game logs complete: {args.season} {args.division}',
             f"  teams with games    {info['teams']}",
             f"  games indexed       {info['indexed_games']:,}",
             f"  rows written        {info['rows']:,}"]
    for key,label in [('files_unreadable','files unreadable'),
                      ('rows_without_box_score','rows w/o box score'),
                      ('files_unsupported','files unsupported'),
                      ('games_unidentified','games unidentified'),
                      ('entries_outside_season_window','outside season'),
                      ('games_incomplete','games incomplete'),('duplicates','duplicates removed'),
                      ('exhibition_rows','exhibition rows'),('neutral_rows','neutral-site rows'),
                      ('rows_unknown_game_type','unclassified rows'),('rows_unknown_venue','unknown venue rows')]:
        if info.get(key):
            lines.append(f"  {label:<20}{info[key]:,}")
    lines.extend([f'  elapsed             {mins}m {secs:02d}s',
                  f'  csv                 {output}', f"  data dir            {info['data_dir']}"])
    print('\n'.join(lines), file=sys.stderr)
    return 0 if rows else 1


def cmd_scorecard(args):
    from datetime import datetime, date
    from zoneinfo import ZoneInfo
    from mbb import scorecard, metadata
    from mbb.games import resolve_game_data_dir, slugify
    from mbb.scorecard_report import render_text
    manifest = logs.load_manifest(resolve_game_data_dir(args.data_dir),args.teams_file,args.season)
    target_id = scorecard.resolve_team(args.team,manifest)
    end = date(int(args.season[:4])+1,6,30)
    as_of = date.fromisoformat(args.as_of) if args.as_of else min(datetime.now(ZoneInfo('America/New_York')).date(),end)
    if not date(int(args.season[:4]),7,1)<=as_of<=end:
        raise ValueError('Cutoff date must fall within the requested academic season')
    if args.refresh_metadata and args.metadata_file:
        raise ValueError('--refresh-metadata cannot be used with --metadata-file')
    if args.refresh_metadata and args.offline:
        raise ValueError('--refresh-metadata cannot be used with --offline')
    if args.refresh_metadata:
        print('Refreshing schedule metadata; game files remain local Sidearm/WMT data.',file=sys.stderr)
        meta = metadata.refresh_metadata(args.season,manifest,target_id,args.workers)
    else:
        meta = metadata.load_metadata(args.season,manifest,args.metadata_file)
    rows,info = logs.build_game_logs(args.season,'I',args.data_dir,args.teams_file,metadata=meta)
    excluded_ids=sorted({scorecard.resolve_team(value,manifest) for value in args.exclude_opponent})
    if args.each_game and (excluded_ids or args.exclude_game):
        raise ValueError('--each-game cannot be combined with --exclude-opponent or --exclude-game')
    def build(**exclusions):
        report=scorecard.build_report(rows,manifest,meta,target_id,args.season,as_of.isoformat(),args.min_games,args.min_coverage,**exclusions)
        report['archive_summary']={k:str(v) if isinstance(v,Path) else v for k,v in info.items()}
        return report
    report=build(exclude_opponent_ids=excluded_ids,exclude_games=args.exclude_game)
    base=GAMES_DIR/'scorecards'/args.season/slugify(manifest[target_id])
    out = Path(args.out_dir) if args.out_dir else base
    if report['analysis_exclusions'] and not args.out_dir:
        if excluded_ids and not args.exclude_game:
            out=base/('without-'+'-and-'.join(slugify(manifest[i]) for i in excluded_ids))
        else:
            out=base/scorecard.variant_directory(report)
        if (base/'report.html').exists():report['full_report_url']=(base/'report.html').resolve().as_uri()
    path = scorecard.write_report(report,out)
    if args.format=='json':
        print(json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False))
    else:
        print(render_text(report))
    print(f'Report: {path}',file=sys.stderr)
    if args.each_game:
        written=set()
        for game in report['diagnostics']:
            variant=build(exclude_games=[game['date']])
            folder=out/scorecard.variant_directory(variant)
            variant['full_report_url']=(out/'report.html').resolve().as_uri()
            scorecard.write_report(variant,folder);written.add(folder.name)
            s=variant['summary']
            print(f"{variant['analysis_label']}: {s['wins']}–{s['losses']}, adjusted net {s['adj_net']:+.1f} | {folder}",file=sys.stderr)
        for stale in scorecard.stale_variants(out,target_id,written):
            shutil.rmtree(stale)
            print(f'Removed stale exclusion view: {stale}',file=sys.stderr)
    return 0


def cmd_players(args):
    from datetime import datetime,date
    from zoneinfo import ZoneInfo
    from mbb import metadata,players,scorecard
    from mbb.games import resolve_game_data_dir
    manifest=logs.load_manifest(resolve_game_data_dir(args.data_dir),args.teams_file,args.season)
    end=date(int(args.season[:4])+1,6,30)
    cutoff=date.fromisoformat(args.as_of) if args.as_of else min(datetime.now(ZoneInfo('America/New_York')).date(),end)
    if not date(int(args.season[:4]),7,1)<=cutoff<=end:
        raise ValueError('Cutoff date must fall within the requested academic season')
    if args.min_3pa<0 or not 0<=args.min_coverage<=1:
        raise ValueError('Minimum 3PA must be nonnegative and minimum coverage must be between 0 and 1')
    team_ids={scorecard.resolve_team(value,manifest) for value in args.team} if args.team else None
    meta=metadata.load_metadata(args.season,manifest,args.metadata_file)
    rows,info=logs.build_game_logs(args.season,'I',args.data_dir,args.teams_file,metadata=meta)
    def progress(done,total,team):
        if done%50==0 or done==total:print(f'Players: {done}/{total} teams processed',file=sys.stderr)
    report=players.build_report(rows,manifest,meta,args.season,cutoff.isoformat(),args.min_3pa,args.split,
        team_ids,args.min_coverage,args.require_complete_threes,args.sort,on_team=progress)
    report['archive_summary']={k:str(v) if isinstance(v,Path) else v for k,v in info.items()}
    suffix=('_teams_'+'-'.join(map(str,sorted(team_ids)))) if team_ids else ''
    if args.split!='all':suffix+='_'+args.split
    if args.min_3pa!=10:suffix+=f'_min3pa{args.min_3pa}'
    output=Path(args.output) if args.output else GAMES_DIR/'players'/args.season/f'players{suffix}.csv'
    players.write_report(report,output)
    if args.format=='json':
        print(json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False))
    elif args.format=='csv':
        print(output.read_text(),end='')
    else:
        print(f"{report['qualifying_players']} players with {args.min_3pa}+ 3PA · {args.season} · through {cutoff} · {args.split}")
        print(f"{report['teams_with_games']}/{report['selected_teams']} selected DI teams have usable games; {report['teams_with_complete_threes']} have complete player three-point totals.")
        print(f'Sorted by {args.sort}, descending. Shares and percentages are fractions in CSV/JSON.')
    print(f'Players CSV: {output}',file=sys.stderr)
    print(f'Coverage CSV: {output.with_suffix(".coverage.csv")}',file=sys.stderr)
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog='mbb', description='NCAA men’s basketball directory and fetching')
    sub = p.add_subparsers(dest='command', required=True)
    publication=sub.add_parser('site',help='Prepare report snapshots and build the GitHub Pages site').add_subparsers(dest='action',required=True)
    for action in ['snapshot','build']:
        command=publication.add_parser(action,help='Save publication inputs' if action=='snapshot' else 'Build and validate static pages')
        command.add_argument('-s','--season',required=True)
        command.add_argument('--source-dir',help='Input root containing season directories (default: scorecards for snapshot; site-data for build)')
        command.add_argument('--out-dir',help='Output root (default: site-data for snapshot; _site for build)')
    def filters(parser, season=True):
        parser.add_argument('--teams-file', default=str(TEAMS_FILE))
        parser.add_argument('-teams', '--teams', nargs='+', type=int)
        parser.add_argument('-team', '--team', dest='teams', action='append', type=int)
        parser.add_argument('--division', choices=['I', 'II', 'III'])
        if season:
            parser.add_argument('-s', '--season', required=True)
        return parser
    t = sub.add_parser('teams').add_subparsers(dest='action', required=True)
    sync = filters(t.add_parser('sync'))
    sync.add_argument('--source', choices=['auto','ncaa','espn'], default='auto')
    v = filters(t.add_parser('verify'))
    v.add_argument('--workers', type=int, default=4)
    v.add_argument('--limit', type=int)
    l = filters(sub.add_parser('list-teams'), False)
    l.add_argument('--format', choices=['csv', 'json'], default='csv')
    l.add_argument('--verified', action='store_true')
    l.add_argument('-s', '--season')
    for cmd in ['scrape', 'games']:
        c = filters(sub.add_parser(cmd))
        c.add_argument('--workers', type=int, default=4)
        c.add_argument('--report')
        c.add_argument('--source', choices=['auto','athletics','espn'],
                       default='athletics' if cmd == 'games' else 'auto',
                       help=('Game provider (default: athletics = Sidearm/WMT; auto also uses athletics)'
                             if cmd == 'games' else 'Roster provider (default: auto)'))
        if cmd == 'scrape':
            c.add_argument('--out-dir')
            c.add_argument('-output', '--out', dest='output')
            c.add_argument('--db', nargs='?', const=str(DB_PATH))
            c.add_argument('--use-playwright', action='store_true')
        else:
            c.add_argument('--data-dir')
            c.add_argument('--skip-existing', action='store_true')
            c.add_argument('--headed', action='store_true')
    log = sub.add_parser('logs', help='Build a WBB-compatible game log CSV from local Sidearm/WMT JSON')
    log.add_argument('-s', '--season', required=True)
    log.add_argument('-d', '--division', required=True, choices=['I','II','III'])
    log.add_argument('-output', '--out', dest='output')
    log.add_argument('--out-dir', default=str(GAMES_DIR), metavar='DIR')
    log.add_argument('--data-dir', metavar='DIR', help='Game archive (default: ../mbb-game-data or MBB_GAME_DATA_DIR)')
    log.add_argument('--teams-file', help='Override archive/repository team metadata')
    log.add_argument('--verbose', action='store_true')
    log.add_argument('--quiet', action='store_true')
    card = sub.add_parser('scorecard', help='Build a team comparison scorecard with game and player diagnostics')
    card.add_argument('-s','--season',required=True)
    card.add_argument('-team','--team',default='392',help='NCAA institution ID or exact team name (default: Maryland)')
    card.add_argument('--as-of',help='Cutoff date YYYY-MM-DD (default: today or end of requested season)')
    card.add_argument('--exclude-opponent',action='append',default=[],metavar='TEAM',help='Sensitivity view excluding the target team’s games against this opponent from both teams; repeatable ID or exact name')
    card.add_argument('--exclude-game',action='append',default=[],metavar='DATE',help='Sensitivity view excluding one of the target team’s games, named by date (YYYY-MM-DD) or archive game key; repeatable')
    card.add_argument('--each-game',action='store_true',help='Also write one exclusion view per included game and remove other saved exclusion views for this team')
    card.add_argument('--data-dir',help='Local Sidearm/WMT game archive')
    card.add_argument('--teams-file',help='Override team metadata')
    card.add_argument('--metadata-file',help='Override schedule metadata sidecar')
    card.add_argument('--refresh-metadata',action='store_true',help='Refresh ESPN schedule labels and the target official schedule; does not fetch game JSON')
    card.add_argument('--offline',action='store_true',help='Use cached metadata only (default behavior)')
    card.add_argument('--workers',type=int,default=8)
    card.add_argument('--min-games',type=int,default=5,help='Minimum usable DI games for comparison eligibility')
    card.add_argument('--min-coverage',type=float,default=.8,help='Minimum share of known completed DI games (default: 0.8)')
    card.add_argument('--out-dir',help='Directory for HTML, CSV, and JSON reports')
    card.add_argument('--format',choices=['text','json'],default='text',help='Terminal output format')
    player=sub.add_parser('players',help='Export Division I player shooting totals and share of team 3PA')
    player.add_argument('-s','--season',required=True)
    player.add_argument('--as-of',help='Cutoff date YYYY-MM-DD (default: today or requested season end)')
    player.add_argument('--min-3pa',type=int,default=10,help='Minimum player three-point attempts, inclusive (default: 10)')
    player.add_argument('--split',choices=['all','wins','losses'],default='all')
    player.add_argument('--team',action='append',help='NCAA institution ID or exact team name; repeatable (default: all DI teams)')
    player.add_argument('--sort',choices=['three_attempted_share','three_attempted','three_pct','three_made'],default='three_attempted_share')
    player.add_argument('--min-coverage',type=float,default=0,help='Minimum team known-schedule coverage, 0–1 (default: 0)')
    player.add_argument('--require-complete-threes',action='store_true',help='Require player 3PM and 3PA to reconcile with team totals in every included game')
    player.add_argument('--data-dir',help='Local Sidearm/WMT game archive')
    player.add_argument('--teams-file',help='Override team metadata')
    player.add_argument('--metadata-file',help='Override cached schedule metadata')
    player.add_argument('--offline',action='store_true',help='Use local archive and cached metadata only (always enabled)')
    player.add_argument('--out','--output',dest='output',help='Player CSV path (default: ncaa/games/players/<season>/players.csv)')
    player.add_argument('--format',choices=['text','csv','json'],default='text',help='Stdout format; CSV and report sidecars are always saved')
    e = sub.add_parser('export')
    e.add_argument('-s', '--season', required=True)
    e.add_argument('--db', default=str(DB_PATH))
    e.add_argument('--out', dest='output')
    q = sub.add_parser('query')
    q.add_argument('sql')
    q.add_argument('--db', default=str(DB_PATH))
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if getattr(args,'verbose',False) and not getattr(args,'quiet',False) else logging.WARNING)
    try:
        if getattr(args, 'season', None):
            validate_season(args.season)
        if getattr(args, 'workers', 1) < 1:
            raise ValueError('workers must be at least 1')
        return run(args)
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        return 1
