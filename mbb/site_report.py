"""Static pages and browser-local filtering for the MBB publication."""
from datetime import datetime,timezone
from html import escape

from mbb.site import relative_url

esc=lambda value:escape(str(value),quote=True)

CSS='''
:root{color-scheme:light;--ink:#202a36;--muted:#5c6877;--red:#b71936;--line:#dce1e6;--paper:#faf9f6}*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.6 system-ui,-apple-system,sans-serif}a{color:var(--red);text-underline-offset:3px}a:hover{text-decoration-thickness:2px}a:focus-visible,button:focus-visible,input:focus-visible,select:focus-visible{outline:3px solid #b47b12;outline-offset:3px}.site-nav{border-bottom:1px solid var(--line);background:white;padding:16px max(20px,calc((100vw - 1160px)/2));display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap;font:14px/1.5 system-ui}.site-nav .brand{font-size:18px;font-weight:800;color:var(--ink);text-decoration:none}.site-nav .nav-links{display:flex;flex-wrap:wrap;gap:20px}.site-nav a[aria-current=page]{font-weight:750;color:var(--ink)}.site-shell{max-width:1160px;margin:auto;padding:48px 24px 64px}.site-shell h1{font-size:clamp(32px,5vw,54px);line-height:1.1;letter-spacing:-1.6px;margin:12px 0 20px}.site-shell h2{font-size:25px;line-height:1.25;margin:0 0 12px}.site-shell h3{font-size:18px;margin:0 0 9px}.site-shell p{margin:8px 0 18px}.eyebrow{font-size:12px;font-weight:800;letter-spacing:2px;text-transform:uppercase;color:var(--red)}.lede{font-size:20px;max-width:760px;color:var(--muted)}.muted{color:var(--muted)}.site-shell .rule{height:4px;background:var(--red);width:58px;margin-bottom:24px}.site-shell section{margin:36px 0}.site-shell .panel,.team-card{background:white;border:1px solid var(--line);border-radius:10px;padding:26px}.site-shell .section-heading{display:flex;gap:20px;align-items:baseline;justify-content:space-between;flex-wrap:wrap}.site-shell .filters{display:flex;gap:14px;flex-wrap:wrap;align-items:end;margin:22px 0 8px}.site-shell .filters label{display:block;font-size:13px;font-weight:700;margin-bottom:6px}.site-shell .search-field{flex:1;min-width:200px;max-width:600px}.site-shell input,.site-shell select{font:inherit;padding:11px 13px;border:1px solid #bac4ce;border-radius:6px;background:white;max-width:100%}.site-shell input{width:100%}.team-card{border-top:4px solid var(--red);margin-top:20px}.team-card h2{font-size:30px;margin:2px 0 4px}.site-shell .stats{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin:24px 0}.site-shell .stat{border:1px solid var(--line);border-radius:7px;padding:18px;background:white}.site-shell .stat strong{font-size:30px;display:block;line-height:1.3}.site-shell .stat small{color:var(--muted)}.site-shell .report-links{display:flex;flex-wrap:wrap;gap:12px}.site-shell .button{display:inline-block;text-decoration:none;font-weight:650;border:1px solid var(--red);border-radius:5px;padding:10px 15px}.site-shell .button.primary{background:var(--red);color:white}.site-shell .note{background:#fff3df;border-left:4px solid #b47b12;padding:14px 18px}.site-shell .scroll{overflow-x:auto}.site-shell table{border-collapse:collapse;width:100%;font-size:14px}.site-shell th{text-align:left;text-transform:uppercase;letter-spacing:.5px;font-size:11px;background:#f3f5f7;color:var(--muted)}.site-shell th,.site-shell td{padding:12px;border-bottom:1px solid var(--line);vertical-align:top}.site-shell td:first-child{font-weight:650}.site-shell table caption{text-align:left;font-weight:700;margin:15px 0}.site-shell .badge{font-size:12px;padding:3px 7px;border:1px solid var(--line);border-radius:4px;white-space:nowrap}.site-shell footer{border-top:1px solid var(--line);margin-top:48px;padding-top:20px;font-size:13px;color:var(--muted)}.publication-views{background:white;border-bottom:1px solid #dce1e6;padding:10px max(20px,calc((100vw - 1160px)/2));font:14px/1.5 system-ui;display:flex;flex-wrap:wrap;gap:18px}.publication-views a[aria-current=page]{font-weight:750;color:#202a36}.publication-views{align-items:center}.view-picker{display:flex;flex-wrap:wrap;align-items:center;gap:8px}.view-picker label{font-weight:700}.view-picker select,.view-picker button{font:inherit;padding:7px 10px;border:1px solid #bac4ce;border-radius:6px;background:white;color:#202a36;max-width:100%}.view-picker button{border-color:#b71936;background:#b71936;color:white;font-weight:650;cursor:pointer}.view-picker button:hover{background:#8f1129}.view-links{display:flex;flex-wrap:wrap;gap:4px 14px}.site-shell [hidden]{display:none!important}@media(max-width:650px){.site-shell{padding:32px 18px}.site-shell .stats{grid-template-columns:1fr}.site-shell .stat strong{font-size:25px}.site-shell .panel,.team-card{padding:20px}.site-shell .lede{font-size:18px}.site-shell .filters>div{width:100%}.site-shell .filters select{width:100%}.site-nav .nav-links{gap:14px}}
'''

JS=r'''
(()=>{
 const normalize=value=>value.normalize('NFKD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/[^a-z0-9]/g,'');
 document.querySelectorAll('[data-filter]').forEach(input=>{
  const root=document.getElementById(input.dataset.filter),status=document.getElementById(input.dataset.status);
  const eligibility=document.getElementById(input.dataset.eligibility);
  function filter(){
   const query=normalize(input.value);let shown=0;
   root.querySelectorAll('[data-search]').forEach(item=>{
    item.hidden=!normalize(item.dataset.search).includes(query)||(eligibility&&eligibility.value!=='all'&&item.dataset.eligible!==eligibility.value);
    if(!item.hidden)shown++;
   });
   status.textContent=shown?shown+' '+input.dataset.noun+(shown===1?'':'s')+' shown.':'No matching '+input.dataset.noun+'s. Try a different team or conference.';
  }
  input.addEventListener('input',filter);eligibility?.addEventListener('change',filter);
 });
 document.querySelectorAll('[data-view-picker]').forEach(form=>{
  form.addEventListener('submit',event=>{event.preventDefault();location.href=form.elements.view.value;});
 });
})();
'''

DOWNLOADS={
 'scorecard.json':'Complete scorecard data and methodology',
 'scorecard.csv':'Team metrics and peer comparisons',
 'games.csv':'Game-by-game diagnostics and source references',
 'coverage.csv':'Division I comparison eligibility and known-schedule coverage',
 'players.csv':'Player totals and team shares by result split',
 'player_games.csv':'Player game logs',
 'player_reconciliation.csv':'Player totals compared with team box scores',
 'lineup_stability.csv':'Team rotation continuity comparisons',
 'lineup_games.csv':'Game-by-game rotation continuity',
 'shooting_teams.csv':'Team shooting rates and attempts',
 'shooting_comparisons.csv':'National and conference shooting comparisons',
 'scoring_margins.csv':'Two-point, three-point, and free-throw margins by game',
 'scoring_margin_summary.csv':'Scoring margins by result split',
 'shooting_expectations.csv':'Opponent-adjusted shooting baselines by game',
 'shooting_expectation_summary.csv':'Summary of shooting versus opponent baselines',
}


def nav(route='',current=''):
    def link(path,label,key):
        return f'<a href="{esc(relative_url(route,path))}"'+(' aria-current="page"' if current==key else '')+f'>{label}</a>'
    return f'''<nav class="site-nav" aria-label="Main navigation"><a class="brand" href="{esc(relative_url(route,'index.html'))}">MBB / The scorecards</a>
<div class="nav-links">{link('index.html','Scorecards','home')}{link('downloads/index.html','Downloads','downloads')}{link('coverage/index.html','Updates &amp; coverage','coverage')}</div></nav>'''


def shell(title,body,route='',current=''):
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)} · MBB</title><meta name="description" content="Division I men's basketball scorecards, player diagnostics, and transparent data coverage.">
<link rel="stylesheet" href="{esc(relative_url(route,'assets/site.css'))}"></head><body>{nav(route,current)}
<main class="site-shell"><div class="rule"></div>{body}
<footer>Built from collected Sidearm/WMT game data and schedule metadata. Independent analysis; not an official NCAA ranking.
<a href="{esc(relative_url(route,'coverage/index.html'))}">Methods, updates, and coverage</a>.</footer></main>
<script src="{esc(relative_url(route,'assets/site.js'))}" defer></script></body></html>'''


def game_label(game):
    where={'Away':'at ','Neutral':'vs. '}.get(game['venue'],'vs. ')
    neutral=' (neutral)' if game['venue']=='Neutral' else ''
    return f"{game['date']} · {where}{game['opponent']}{neutral} · {game['result']} {game['team_score']}–{game['opponent_score']}"


def report_navigation(item,items):
    """Full scorecard plus a menu that opens the view excluding any one game."""
    route=item['route'];tid=item['report']['team_id']
    related=[i for i in items if i['report']['team_id']==tid]
    full=next(i for i in related if not i['variant'])
    single={i['excluded_dates'][0]:i for i in related if len(i['excluded_dates'])==1}
    url=lambda other:esc(relative_url(route,other['route']+'/index.html'))
    options=[f'<option value="{url(full)}"'+(' selected' if item is full else '')+'>No games excluded (full scorecard)</option>']
    fallback=[]
    for game in full['report']['diagnostics']:
        other=single.get(game['date'])
        if not other:continue
        options.append(f'<option value="{url(other)}"'+(' selected' if other is item else '')+f'>{esc(game_label(game))}</option>')
        fallback.append(f'<a href="{url(other)}"'+(' aria-current="page"' if other is item else '')+f'>{esc(game_label(game))}</a>')
    others=[i for i in related if i['variant'] and len(i['excluded_dates'])!=1]
    links=[f'<a href="{url(full)}"'+(' aria-current="page"' if item is full else '')+'>Full scorecard</a>']
    links+=[f'<a href="{url(i)}"'+(' aria-current="page"' if i is item else '')+f'>{esc(i["label"])}</a>' for i in others]
    picker=''
    if len(options)>1:
        picker=(f'<form class="view-picker" data-view-picker><label for="excluded-game">Exclude a game</label>'
            f'<select id="excluded-game" name="view">{"".join(options)}</select><button type="submit">Show scorecard</button></form>'
            f'<noscript><div class="view-links">{"".join(fallback)}</div></noscript>')
    return (f'<link rel="stylesheet" href="{esc(relative_url(route,"assets/site.css"))}">'
        f'<script src="{esc(relative_url(route,"assets/site.js"))}" defer></script>'+nav(route)
        +'<nav class="publication-views" aria-label="Scorecard views"><div class="view-links">'+''.join(links)+'</div>'+picker+'</nav>')


def redirect(target):
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta http-equiv="refresh" content="0; url={esc(target)}">
<link rel="canonical" href="{esc(target)}"><title>Scorecard moved · MBB</title></head><body><p>This scorecard view moved. <a href="{esc(target)}">Open it here</a>.</p></body></html>'''


def aliases(report):
    point=next((p for p in report['scatter'] if p['team_id']==report['team_id']),{})
    return point.get('aliases',[])


def home(items,season):
    full=[i for i in items if not i['variant']];cards=[]
    for item in full:
        r=item['report'];s=r['summary'];related=[i for i in items if i['report']['team_id']==r['team_id']]
        search=' '.join([r['team'],str(r['team_id']),r['conference'],*aliases(r)])
        links=f'<a class="button primary" href="{esc(item["route"])}/index.html">Open scorecard</a>'
        views=sum(len(i['excluded_dates'])==1 for i in related)
        exclusions=f'<p class="muted">Exclude any one of {views} games from inside the scorecard; each view refits the ratings without that game.</p>' if views else ''
        cards.append(f'''<article class="team-card" data-search="{esc(search)}"><div class="eyebrow">{esc(r['conference'])}</div><h2>{esc(r['team'])}</h2>
<p class="muted">{s['wins']}–{s['losses']} · {s['games']} regular-season DI games · Through <time>{esc(r['as_of'])}</time></p>
<p>Compare shooting, opponent-adjusted offense and defense, player contributions, and rotation continuity.</p>{exclusions}<div class="report-links">{links}</div></article>''')
    body=f'''<div class="eyebrow">Men’s college basketball · {esc(season)}</div><h1>See what is driving<br>the results.</h1>
<p class="lede">Team scorecards that put the box score in context. Explore the comparisons, follow the game-by-game evidence, and download the data.</p>
<section aria-labelledby="available-title"><div class="section-heading"><h2 id="available-title">Published scorecards</h2><span class="muted">{len(full)} team · {len(items)} views</span></div>
<div class="filters"><div class="search-field"><label for="team-search">Find a published team</label><input id="team-search" type="search" placeholder="Search team, nickname, or conference" data-filter="scorecard-directory" data-status="team-status" data-noun="team"></div></div>
<p id="team-status" class="muted" role="status" aria-live="polite">{len(full)} team{'s' if len(full)!=1 else ''} shown.</p><div id="scorecard-directory">{''.join(cards)}</div></section>
<section class="panel"><h2>Read the evidence with the sample.</h2><p>Each scorecard can drop any single game. Choose it from the <strong>Exclude a game</strong> menu at the top of the scorecard. That game is removed from both teams, the ratings are refit, and every comparison is recalculated. Search inside either chart once to highlight the same comparison teams in both.</p>
<p>National comparisons use the eligible teams in the collected archive. Not every team has a published scorecard.</p><a href="coverage/index.html">Check data dates and Division I coverage →</a></section>'''
    return shell('Scorecards',body,current='home')


def downloads(items,season):
    sections=[]
    for item in items:
        if item['variant']:continue
        r=item['report'];prefix=relative_url('downloads',item['route'])
        rows=''.join(f'<tr><td><a href="{esc(prefix)}/{esc(name)}" download>{esc(name)}</a></td><td>{esc(DOWNLOADS[name])}</td></tr>' for name in item['downloads'])
        sections.append(f'''<section class="panel"><h2>{esc(r['team'])} · {esc(item['label'])}</h2><p class="muted">{esc(season)} · Through {esc(r['as_of'])} · {r['summary']['games']} included games</p>
<div class="report-links"><a class="button primary" href="{esc(prefix)}/downloads.zip" download>Download all data (.zip)</a><a class="button" href="{esc(prefix)}/index.html">Open scorecard</a></div>
<div class="scroll"><table><caption>Data files for this view</caption><thead><tr><th scope="col">File</th><th scope="col">Contents</th></tr></thead><tbody>{rows}</tbody></table></div></section>''')
        variants=[i for i in items if i['variant'] and i['full_route']==item['route']]
        if not variants:continue
        rows=[]
        for v in variants:
            vp=relative_url('downloads',v['route'])
            rows.append(f'''<tr><td>{esc(v['label'])}</td><td>{v['report']['summary']['games']}</td><td><a href="{esc(vp)}/downloads.zip" download>All data (.zip)</a> · <a href="{esc(vp)}/scorecard.json" download>scorecard.json</a></td><td><a href="{esc(vp)}/index.html">Open</a></td></tr>''')
        sections.append(f'''<section class="panel"><h2>{esc(r['team'])} · Game exclusions</h2><p>Each view removes the listed game and recalculates everything. Its .zip has the same files as the full scorecard.</p>
<div class="scroll"><table><caption>Downloads by excluded game</caption><thead><tr><th scope="col">View</th><th scope="col">Included games</th><th scope="col">Data</th><th scope="col">Scorecard</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div></section>''')
    return shell('Downloads',f'''<div class="eyebrow">{esc(season)} · Open data</div><h1>Take the data with you.</h1><p class="lede">Every scorecard has its own complete set of downloads. Percentages and shares are fractions in CSV and JSON.</p><p>Public source URLs are retained. References beginning <code>archive:</code> identify the original collected game file; they are provenance IDs, not hosted game downloads.</p>'''+''.join(sections),'downloads','downloads')


def coverage(items,season,built):
    baseline=max((i for i in items if not i['variant']),key=lambda i:i['report']['as_of'])
    r=baseline['report'];teams=r['coverage'];eligible=sum(t['eligible'] for t in teams)
    rows=[]
    for t in teams:
        fraction='—' if t['coverage'] is None else f"{t['coverage']:.0%}"
        rows.append(f'''<tr data-search="{esc(t['team']+' '+t.get('conference','')+' '+str(t['team_id']))}" data-eligible="{str(t['eligible']).lower()}"><td>{esc(t['team'])}</td><td>{esc(t.get('conference',''))}</td><td>{t['usable_games']} / {t['known_completed_di_games']}</td><td>{fraction}</td><td>{t.get('missing_known_games',0)}</td><td>{'Eligible' if t['eligible'] else 'Ineligible'}</td><td>{esc(t['reason'] or 'Meets sample and coverage rules')}</td></tr>''')
    views=[]
    for item in items:
        d=item['report'];c=d['target_coverage'];captured=d.get('publication_snapshot_at','Not recorded')
        views.append(f'''<tr><td><a href="{esc(relative_url('coverage',item['route']+'/index.html'))}">{esc(d['team'])} · {esc(item['label'])}</a></td><td>{esc(d['as_of'])}</td><td>{d['summary']['games']}</td><td>{c['usable_games']} / {c['known_completed_di_games']}</td><td>{d['eligible_teams']} / {d['division_i_teams']}</td><td>{esc(captured)}</td></tr>''')
    build_label=datetime.fromisoformat(built).astimezone(timezone.utc).strftime('%B %d, %Y · %H:%M UTC')
    body=f'''<div class="eyebrow">{esc(season)} · Updates &amp; coverage</div><h1>Know what is in<br>the comparison.</h1><p class="lede">Data dates, missing games, and eligibility travel with every report. Publishing a new site build does not fetch new games.</p>
<div class="stats"><div class="stat"><strong>{esc(r['as_of'])}</strong><small>Reference report data cutoff</small></div><div class="stat"><strong>{eligible} / {len(teams)}</strong><small>Teams eligible in the reference report</small></div><div class="stat"><strong>{len(items)}</strong><small>Published scorecard views</small></div></div>
<p class="muted">Site built {esc(build_label)}. <a href="../build-info.json">Build details</a>.</p>
<section class="panel"><h2>Published updates</h2><p>Snapshots record when saved analysis was prepared for publication. The cutoff is the latest date eligible games may enter that analysis; it does not guarantee every game through that date was downloaded.</p>
<div class="scroll"><table><caption>Dates and sample sizes by view</caption><thead><tr><th>Report</th><th>Data through</th><th>Included games</th><th>Target usable / known</th><th>Eligible DI teams</th><th>Snapshot prepared (UTC)</th></tr></thead><tbody>{''.join(views)}</tbody></table></div></section>
<section class="panel"><h2>Division I coverage</h2><p>Reference: {esc(r['team'])} · full scorecard · through {esc(r['as_of'])}. Eligibility requires at least {r['minimum_games']} usable games and {r['minimum_coverage']:.0%} of the known completed DI schedule. Sensitivity views recompute their own eligibility after intentional exclusions.</p>
<p class="note">Known-schedule coverage is a lower-bound check. A stale or incomplete schedule can leave unlisted games missing even when a team shows 100% coverage. These are archive comparisons, not complete official rankings.</p>
<div class="filters"><div class="search-field"><label for="coverage-search">Find a team or conference</label><input id="coverage-search" type="search" placeholder="Search coverage" data-filter="coverage-rows" data-status="coverage-status" data-noun="team" data-eligibility="coverage-eligibility"></div><div><label for="coverage-eligibility">Comparison eligibility</label><select id="coverage-eligibility"><option value="all">All teams</option><option value="true">Eligible</option><option value="false">Ineligible</option></select></div></div>
<p id="coverage-status" class="muted" role="status" aria-live="polite">{len(teams)} teams shown.</p><div class="scroll"><table><caption>Known completed regular-season Division I games</caption><thead><tr><th>Team</th><th>Conference</th><th>Usable / known</th><th>Coverage</th><th>Missing known games</th><th>Eligibility</th><th>Reason</th></tr></thead><tbody id="coverage-rows">{''.join(rows)}</tbody></table></div>
<p><a href="{esc(relative_url('coverage',baseline['route']+'/coverage.csv'))}" download>Download reference coverage CSV</a></p></section>
<section class="panel"><h2>How updates work</h2><p>Game fetching and analysis happen before publication. A saved snapshot generates the HTML and every download together. GitHub Pages serves that saved release; it does not run the scrapers when you visit.</p><p>Exhibitions, unconfirmed classifications, and invalid box scores are excluded. Opponent and venue adjustments, player reconciliation, and rotation continuity methods are documented in each scorecard.</p><p>Each game-exclusion view removes one of the team’s games from both teams’ results, refits the model, and recalculates every comparison. Its downloads represent that same view.</p><p>Local computer paths are removed from published data. Public schedule URLs remain available in source fields; <code>archive:</code> references preserve game-file identity without exposing a local address.</p><a href="../downloads/index.html">Browse all data downloads →</a></section>'''
    return shell('Updates and coverage',body,'coverage','coverage')
