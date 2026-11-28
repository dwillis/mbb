"""Self-contained scorecard HTML and terminal summaries."""
from html import escape
from mbb import team_search


def fmt(value,kind='number',signed=False):
    if value is None:return '—'
    if kind=='pct':return f'{value*100:{"+" if signed else ""}.1f}%'
    return f'{value:{"+" if signed else ""}.1f}'


def esc(value):return escape(str(value),quote=True)


def pp(value):return '—' if value is None else f'{value*100:+.1f} pp'


def record(p):return f"{p['wins']}–{p['losses']}" if p else '—'


def table(headers,body):
    return '<div class="scroll"><table><thead><tr>'+''.join(f'<th>{esc(h)}</th>' for h in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join(f'<td>{cell}</td>' for cell in row)+'</tr>' for row in body)+'</tbody></table></div>'


def count(value):
    return '—' if value is None else f'{value:g}'


def analysis_banner(r):
    if not r.get('analysis_exclusions'):return ''
    games='; '.join(f"{g['date']} vs {g['opponent']} ({g['team_score']}–{g['opponent_score']})" for g in r['analysis_exclusions'])
    link=f' <a href="{esc(r["full_report_url"])}">Open the full report</a>.' if r.get('full_report_url') else ''
    return f'''<p class="note" id="analysis-exclusion-note"><strong>{esc(r['analysis_label'])}</strong> · Excluded: {esc(games)}.
All team and player statistics, chart views, and peer comparisons use the remaining games. The opponent/venue model was refitted after removing the selected game from both teams' results. Coverage denominators exclude this deliberate omission; archive files are unchanged.{link}</p>'''


def lineup_section(r):
    data=r.get('lineup_stability')
    if not data:return ''
    target=data['target'];comparisons=data['comparisons']
    rank=f"{data['rank']} / {data['rank_teams']}" if data['rank'] is not None else '—'
    cards=[('Rotation continuity',fmt(target['continuity'],'pct'),'Higher means a more stable minute allocation'),
        ('Stability rank',rank,'Rank 1 is most stable, not best performance'),
        ('Usable adjacent pairs',f"{target['usable_pairs']} / {target['known_pairs']}",f"{target['complete_minute_games']} complete minute games"),
        ('Stability percentile',fmt(data['stability_percentile']/100 if data['stability_percentile'] is not None else None,'pct'),'Among eligible teams; ties receive half credit')]
    compare=[[esc(r['team']),fmt(target['continuity'],'pct'),str(target['complete_minute_games'])+' games']]
    labels={'division_i':'Eligible DI peers','conference':'Conference peers','similar_schedule':'Similar schedule / pace peers'}
    compare.extend([[labels[c['cohort']],fmt(c['mean_continuity'],'pct'),str(c['teams'])+' teams'] for c in comparisons])
    games=[]
    for g in data['games']:
        changes='; '.join(f"{p['name']} {p['previous_minutes']:g} → {p['minutes']:g} min ({pp(p['share_change'])} of team minutes)" for p in g['biggest_changes'])
        games.append([esc(g['date']),esc(g['previous_opponent'] or g['previous_date']),esc(g['opponent']),
            fmt(g['continuity'],'pct'),esc(changes or g['reason'])])
    teams=[]
    for t in sorted(data['teams'],key=lambda t:(not t['eligible'],t['continuity'] is None,-(t['continuity'] or 0),t['team'])):
        teams.append([esc(t['team']),esc(t['conference']),fmt(t['continuity'],'pct'),
            f"{t['complete_minute_games']} / {t['known_games']}",f"{t['usable_pairs']} / {t['known_pairs']}",
            fmt(t['pair_coverage'],'pct'),'Yes' if t['eligible'] else 'No',esc(t['reason'])])
    eligibility='' if target['eligible'] else f'<p class="note">Target is not eligible for a stability rank: {esc(target["reason"])}. Any observed value is descriptive only.</p>'
    return f'''<section id="lineup-stability"><h2>Lineup stability · rotation continuity</h2>
<p>How consistently does the team distribute minutes among its players? This measure compares each player's share of team minutes between adjacent regular-season DI games. A score of 100% means an identical allocation; moving 10 of 200 player-minutes from one player to another yields 95%. It is a box-score proxy for rotation stability.</p>
<div class="cards">'''+''.join(f'<div class="card"><div class="label">{esc(label)}</div><div class="value">{esc(value)}</div><small>{esc(note)}</small></div>' for label,value,note in cards)+f'''</div>{eligibility}
{table(['Team / comparison group','Mean continuity','Sample'],compare)}
<p class="muted">Peer averages exclude {esc(r['team'])} and weight teams equally. Stability has its own comparison pool: at least {data['minimum_games']} complete minute games, {data['minimum_pairs']} usable adjacent pairs and {fmt(data['minimum_pair_coverage'],'pct')} pair coverage, plus the team scorecard rules. More stable does not necessarily mean more effective.</p>
<h3>Where the rotation changed</h3><p class="muted">Each row compares the current game with the preceding known DI game. The three largest changes show actual box-score minutes and percentage-point changes in normalized minute shares. Missing games break the sequence.</p>
{('<p class="muted">'+str(target['analysis_excluded_pairs'])+' pairs touching an intentionally excluded game were omitted. No new adjacency was created across the gap.</p>') if target.get('analysis_excluded_pairs') else ''}
{table(['Date','Previous opponent','Current opponent','Continuity','Largest minute-share changes / unavailable reason'],games)}
<details><summary>Compare all {len(data['teams'])} Division I teams · {data['rank_teams']} eligible</summary>
<p><input id="lineup-filter" placeholder="Filter stability teams" aria-label="Filter lineup stability teams"></p>
<div id="lineup-teams">{table(['Team','Conference','Continuity','Minute games / known','Pairs / known','Pair coverage','Eligible','Reason'],teams)}</div></details>
<details><summary>Rotation continuity methods and limits</summary><ul>{''.join('<li>'+esc(n)+'</li>' for n in data['notes'])}</ul></details>
<div class="downloads"><a href="lineup_stability.csv">Team stability comparisons CSV</a><a href="lineup_games.csv">Game stability diagnostics CSV</a></div></section>'''


def player_section(r):
    data=r.get('players')
    if not data:return ''
    default='losses' if data['splits']['losses'] else 'all'
    panels=[]
    for split,label in [('losses','Losses'),('all','All games'),('wins','Wins')]:
        players=data['splits'][split]
        checks=[c for c in data['reconciliation'] if split=='all' or c['result']==('L' if split=='losses' else 'W')]
        shooting=[];threes=[];turnovers=[];fouls=[]
        for p in sorted(players,key=lambda p:-(p['two_missed'] or 0)):
            shooting.append([esc(p['name']),str(p['games']),fmt(p['minutes']),
                f"{count(p['two_made'])}/{count(p['two_attempted'])}",fmt(p['two_pct'],'pct'),
                fmt(p['two_attempted_share'],'pct'),count(p['two_missed']),fmt(p['two_missed_share'],'pct'),
                f"{p['shooting_games']}/{p['games']}"])
        for p in sorted(players,key=lambda p:-(p['three_attempted'] or 0)):
            threes.append([esc(p['name']),str(p['games']),fmt(p['minutes']),
                f"{count(p['three_made'])}/{count(p['three_attempted'])}",fmt(p['three_pct'],'pct'),
                fmt(p['three_attempted_share'],'pct'),count(p['three_missed']),fmt(p['three_missed_share'],'pct'),
                f"{p['three_shooting_games']}/{p['games']}"])
        for p in sorted(players,key=lambda p:-(p['turnovers'] or 0)):
            turnovers.append([esc(p['name']),str(p['games']),fmt(p['minutes']),count(p['turnovers']),
                fmt(p['turnovers_share'],'pct'),fmt(p['turnovers_per40']),fmt(p['turnovers_rate_minutes']),
                f"{p['turnover_games']}/{p['games']}"])
        for p in sorted(players,key=lambda p:-(p['fouls'] or 0)):
            fouls.append([esc(p['name']),str(p['games']),fmt(p['minutes']),count(p['fouls']),
                fmt(p['fouls_share'],'pct'),fmt(p['fouls_per40']),fmt(p['fouls_rate_minutes']),str(p['four_foul_games']),
                f"{p['foul_games']}/{p['games']}"])
        coverage=[]
        for key,name in [('two_made','2P made'),('two_attempted','2PA'),('three_made','3P made'),('three_attempted','3PA'),('turnovers','turnovers'),('fouls','personal fouls')]:
            matched=sum(c[key+'_complete'] for c in checks)
            gaps=[c[key+'_gap'] for c in checks]
            gap=count(sum(gaps)) if gaps and all(v is not None for v in gaps) else 'unknown'
            coverage.append(f'{name}: {matched}/{len(checks)} games reconcile; net team-minus-player gap {gap}')
        tm=sum(c['team_two_made'] for c in checks);ta=sum(c['team_two_attempted'] for c in checks)
        th=sum(c['team_three_made'] for c in checks);tha=sum(c['team_three_attempted'] for c in checks)
        team_fouls=[c['team_fouls'] for c in checks]
        totals=f"Team totals: {tm}/{ta} on twos ({fmt(tm/ta if ta else None,'pct')}); {th}/{tha} on threes ({fmt(th/tha if tha else None,'pct')}); {sum(c['team_turnovers'] for c in checks)} turnovers; {count(sum(team_fouls)) if all(v is not None for v in team_fouls) else 'unknown'} personal fouls."
        panels.append(f'<div class="player-panel" data-split="{split}"'+(' hidden' if split!=default else '')+f'''>
<h3>{label} · {len(checks)} games</h3><p>{esc(totals)}</p><p class="muted">{esc('; '.join(coverage))}.</p>
<h3>Two-point shooting · most misses first</h3>{table(['Player','G','Min','2P','2P%','Team 2PA share','Missed 2P','Team miss share','Stat G / G'],shooting)}
<h3>Three-point shooting · most attempts first</h3>{table(['Player','G','Min','3P','3P%','Team 3PA share','Missed 3P','Team miss share','Stat G / G'],threes)}
<h3>Turnovers · most turnovers first</h3>{table(['Player','G','Min','TO','Team TO share','TO / 40','Rate minutes','Stat G / G'],turnovers)}
<h3>Personal fouls · most fouls first</h3>{table(['Player','G','Min','PF','Team PF share','PF / 40','Rate minutes','4+ PF games','Stat G / G'],fouls)}</div>''')
    details=[]
    for p in sorted(data['splits']['all'],key=lambda p:p['name']):
        rows=[]
        for g in data['games']:
            if g['player_id']!=p['player_id']:continue
            rows.append([esc(g['date']),esc(g['opponent']),esc(g['result']),fmt(g['minutes']),
                f"{count(g['two_made'])}/{count(g['two_attempted'])}",fmt(g['two_pct'],'pct'),
                f"{count(g['three_made'])}/{count(g['three_attempted'])}",fmt(g['three_pct'],'pct'),
                count(g['turnovers']),count(g['fouls'])])
        details.append(f'<details><summary>{esc(p["name"])} · game by game</summary>'+table(['Date','Opponent','Result','Min','2P','2P%','3P','3P%','TO','PF'],rows)+'</details>')
    reconciliation=[]
    for c in data['reconciliation']:
        reconciliation.append([esc(c['date']),esc(c['opponent']),str(c['player_rows'])]+[
            f"{count(c['player_'+key])} / {count(c['team_'+key])} (gap {count(c[key+'_gap'])})"
            for key in ['two_made','two_attempted','three_made','three_attempted','turnovers','fouls']])
    return f'''<section id="players"><h2>Who is driving the struggles?</h2>
<p>Player box scores are available for {data['games_with_players']}/{data['included_games']} included games. Select a split to distinguish performance in losses from the full season. Shares include team or unassigned events in the denominator; volume is not a measure of blame.</p>
<p><label for="player-split">Player split </label><select id="player-split">'''+''.join(f'<option value="{s}"'+(' selected' if s==default else '')+f'>{label}</option>' for s,label in [('losses','Losses'),('all','All games'),('wins','Wins')])+'''</select></p>
<p class="muted">G = appearances in the source player rows; Stat G / G = appearances with known counts. A dash means unknown or no attempts. Per-40 rates need playing-time context, especially in small samples. Rate minutes exclude games with missing event counts or minutes.</p>'''+''.join(panels)+''.join(details)+f'''
<details><summary>Player coverage, reconciliation, and limits</summary>{table(['Date','Opponent','Players','Player / team 2P made','Player / team 2PA','Player / team 3P made','Player / team 3PA','Player / team TO','Player / team PF'],reconciliation)}
<ul>{''.join('<li>'+esc(n)+'</li>' for n in data['notes']+data['warnings'])}</ul></details>
<div class="downloads"><a href="players.csv">Player splits CSV</a><a href="player_games.csv">Player game logs CSV</a><a href="player_reconciliation.csv">Player reconciliation CSV</a></div></section>'''


def scatter(report,points=None,bounds=None,label='All games'):
    points=report['scatter'] if points is None else points
    w,h=900,360;left,top=68,25;pw,ph=780,265
    if not points:return '<p>No eligible model comparisons.</p>'
    if bounds is None:
        bounds=(min(p['adj_offense'] for p in points)-3,max(p['adj_offense'] for p in points)+3,
                min(p['adj_defense'] for p in points)-3,max(p['adj_defense'] for p in points)+3)
    xmin,xmax,ymin,ymax=bounds
    def xy(p):return left+(p['adj_offense']-xmin)/(xmax-xmin)*pw,top+(p['adj_defense']-ymin)/(ymax-ymin)*ph
    svg=[f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="{esc(label)}: adjusted offense versus adjusted defense. Better performance is toward the upper right.">']
    for i in range(5):
        x=left+i*pw/4;y=top+i*ph/4
        svg.append(f'<line x1="{x}" y1="{top}" x2="{x}" y2="{top+ph}" stroke="#e6e8eb"/><text x="{x}" y="{top+ph+22}" text-anchor="middle">{xmin+i*(xmax-xmin)/4:.0f}</text>')
        svg.append(f'<line x1="{left}" y1="{y}" x2="{left+pw}" y2="{y}" stroke="#e6e8eb"/><text x="{left-12}" y="{y+4}" text-anchor="end">{ymin+i*(ymax-ymin)/4:.0f}</text>')
    for point in sorted(points,key=lambda p:p['team_id']==report['team_id']):
        x,y=xy(point);target=point['team_id']==report['team_id']
        color='#b71936' if target else ('#b47b12' if point['conference']==report['conference'] else '#8997a6')
        sample=f" · {point['games']} games" if 'games' in point else ''
        names=' '.join([point['team'],*point.get('aliases',[])])
        svg.append(f'<circle data-team-id="{point["team_id"]}" data-team-name="{esc(point["team"])}" data-conference="{esc(point["conference"])}" data-search-names="{esc(names)}" data-base-fill="{color}" data-base-radius="{6 if target else 3}" data-base-opacity="{1 if target else .6}" data-games="{point.get("games",0)}" tabindex="{0 if target else -1}" cx="{x:.2f}" cy="{y:.2f}" r="{6 if target else 3}" fill="{color}" opacity="{1 if target else .6}"><title>{esc(point["team"])}: offense {point["adj_offense"]:.1f}, defense {point["adj_defense"]:.1f}{sample}</title></circle>')
        if target:
            dx=-10 if x>720 else 10;anchor='end' if dx<0 else 'start'
            svg.append(f'<text x="{x+dx:.2f}" y="{y-9:.2f}" text-anchor="{anchor}" fill="#a00f2c" font-weight="700" data-reference-label style="pointer-events:none">{esc(report["team"])}</text>')
    svg.extend([f'<text x="{left+pw/2}" y="{h-10}" text-anchor="middle">Adjusted offense · more points scored →</text>',f'<text transform="translate(17 {top+ph/2}) rotate(-90)" text-anchor="middle">Adjusted defense · fewer points allowed ↑</text>','</svg>'])
    return ''.join(svg)


def scatter_section(r):
    splits=r.get('scatter_splits',{'all':r['scatter'],'wins':[],'losses':[]})
    all_points=[p for points in splits.values() for p in points]
    bounds=(min(p['adj_offense'] for p in all_points)-3,max(p['adj_offense'] for p in all_points)+3,
            min(p['adj_defense'] for p in all_points)-3,max(p['adj_defense'] for p in all_points)+3) if all_points else None
    buttons=[];panels=[]
    for key,label in [('all','All games'),('wins','Wins'),('losses','Losses')]:
        points=splits[key];target=next((p for p in points if p['team_id']==r['team_id']),None)
        buttons.append(f'<button type="button" data-split="{key}" aria-pressed="{"true" if key=="all" else "false"}" aria-controls="scatter-{key}">{label}</button>')
        summary=(f"{r['team']}: {target['games']} games · adjusted offense {fmt(target['adj_offense'])} · defense {fmt(target['adj_defense'])}. "
                 if target else f"{r['team']}: no usable games in this view. ")
        summary+=f'{len(points)} teams plotted.'
        panels.append(f'<div id="scatter-{key}" class="scatter-panel" data-split="{key}"'+(' hidden' if key!='all' else '')+
            f'><p role="status">{esc(summary)}</p>'+scatter(r,points,bounds,label)+'</div>')
    return f'''<section id="efficiency-context"><h2>Offense and defense in context</h2>
<p class="muted">Better performance is toward the upper right. Red: {esc(r['team'])}; gold: conference peers; gray: other eligible teams. Hover over points for names and game counts.</p>
{team_search.controls(r['team'],r['team_id'],kind='efficiency')}
<div class="chart-toggles" role="group" aria-label="Games included in offense and defense chart">{''.join(buttons)}</div>
{''.join(panels)}
<p class="muted">Wins and Losses use each team's own results. Axes stay fixed across views. Comparison eligibility uses all included games before splitting by result; teams with no usable games in the selected split are omitted. Only games with known venues enter this chart.</p>
<details><summary>How split adjustments work</summary><p>All games uses adjusted ratings fitted to the report's included games. Wins and losses hold that model's opponent and venue effects fixed, then estimate each team's offense and defense from its selected games with the same {r['model']['prior_games']:g}-game penalty toward the archive mean. Small splits shrink more strongly; the opponent model is not refitted on winners or losers. These descriptive splits condition on the outcome and are not predictions.</p></details></section>'''


def render_text(r):
    s=r['summary'];c=r['target_coverage']
    lines=[f"{r['team']} comparison scorecard · {r['season']} · through {r['as_of']}",
        f"Record {record(s)} | {s['games']} regular DI games | known-schedule coverage {c['usable_games']}/{c['known_completed_di_games']}",
        f"Eligible comparison teams: {r['eligible_teams']}/{r['division_i_teams']}",
        f"Adjusted offense {fmt(s.get('adj_offense'))} | defense {fmt(s.get('adj_defense'))} | net {fmt(s.get('adj_net'),signed=True)}",'']
    if r.get('analysis_exclusions'):
        lines.insert(1,r['analysis_label']+' · opponent/venue model refitted; intentional exclusions omitted from coverage denominators')
    for m in r['comparisons']:
        if m['metric'] in ['efg','opp_efg','turnover_rate','orb_pct','three_pct']:
            lines.append(f"{m['label']:<30} {fmt(m['team_value'],m['format']):>8}   DI peers {fmt(m['division_i_mean'],m['format']):>8}")
    lines.append('\nGame diagnostics')
    for g in r['diagnostics']:
        lines.append(f"{g['date']} {g['opponent']:<23} {g['venue']:<7} {g['result']} {g['team_score']}-{g['opponent_score']}  {g['flags']}")
    if r.get('players'):
        p=r['players']
        lines.append(f"\nPlayer breakdown: {p['games_with_players']}/{p['included_games']} games with player data; all/wins/losses splits and game logs in HTML and player CSVs.")
    if r.get('lineup_stability'):
        d=r['lineup_stability'];t=d['target'];national=d['comparisons'][0]
        rank=f"{d['rank']}/{d['rank_teams']}" if d['rank'] is not None else 'unranked'
        lines.append(f"Rotation continuity {fmt(t['continuity'],'pct')} | DI peers {fmt(national['mean_continuity'],'pct')} ({national['teams']} teams) | stability rank {rank} | usable pairs {t['usable_pairs']}/{t['known_pairs']}")
    lines.append('\nRanks describe eligible downloaded teams, not all Division I teams.')
    return '\n'.join(lines)


def render_html(r):
    from mbb.shooting_report import render_sections
    from mbb.chart_tooltips import render as chart_tooltips
    s=r['summary'];c=r['target_coverage'];losses=r['splits'].get('losses')
    cards=[('Record',record(s),f"{s['games']} regular-season DI games"),
           ('Adjusted net / 100',fmt(s.get('adj_net'),signed=True),'Schedule and venue model'),
           ('Included / known in view' if r.get('analysis_exclusions') else 'Usable / known games',f"{c['usable_games']} / {c['known_completed_di_games']}",'Target team coverage'),
           ('Eligible comparisons',f"{r['eligible_teams']} / {r['division_i_teams']}",'Archive coverage and sample rules')]
    metric_rows=[]
    for m in r['comparisons']:
        rank=f"{m['rank']} / {m['rank_teams']}" if m['rank'] is not None else '—'
        metric_rows.append([esc(m['label']),f'<strong>{fmt(m["team_value"],m["format"])}</strong>',
            fmt(m['division_i_mean'],m['format']),fmt(m['conference_mean'],m['format']),
            fmt(m['similar_schedule_mean'],m['format']),rank])
    game_rows=[[esc(g['date']),esc(g['opponent']),esc(g['venue']),f"{g['result']} {g['team_score']}–{g['opponent_score']}",
        fmt(g['offense']),fmt(g['defense']),pp(g['efg_edge']),esc(g['flags'])] for g in r['diagnostics']]
    baseline_rows=[[esc(g['opponent']),str(g['opponent_other_games']),fmt(g['opponent_coverage'],'pct'),fmt(g['offense_vs_opponent_baseline'],signed=True),
        fmt(g['defense_vs_opponent_baseline'],signed=True),pp(g['opponent_efg_above_other_games']),
        f"{g['team_three_made']}/{g['team_three_attempted']}",f"{g['opponent_three_made']}/{g['opponent_three_attempted']}",
        fmt(g['equal_three_pct_scenario_margin'],signed=True)] for g in r['diagnostics']]
    split_rows=[]
    for key,label in [('all','All games'),('wins','Wins'),('losses','Losses'),('without_largest_margin_game','Without largest-margin game')]:
        p=r['splits'][key]
        if p:split_rows.append([label,str(p['games']),record(p),fmt(p['net'],signed=True),fmt(p['efg'],'pct'),fmt(p['opp_efg'],'pct'),fmt(p['three_pct'],'pct'),fmt(p['opp_three_pct'],'pct')])
    venue_rows=[[name,record(p),str(p['games'])] for name,p in r['venue_records'].items() if p]
    excluded_rows=[[esc(g['date']),esc(g['opponent']),esc(g['reason'])] for g in r['excluded_games']]
    coverage_rows=[[esc(g['team']),str(g['usable_games']),str(g['known_completed_di_games']),fmt(g['coverage'],'pct'),
        'Yes' if g['eligible'] else 'No',esc(g['reason'])] for g in r['coverage']]
    takeaway=(f"In {losses['games']} losses, {esc(r['team'])} shot {fmt(losses['efg'],'pct')} effective FG% while opponents shot {fmt(losses['opp_efg'],'pct')}. "
              f"Its offensive rebound share was {fmt(losses['orb_pct'],'pct')}, versus {fmt(losses['opp_orb_pct'],'pct')} allowed. These are descriptive gaps, not causal estimates.") if losses else 'No losses in the included games.'
    h=f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(r['team'])} · {esc(r['analysis_label'])+' · ' if r.get('analysis_label') else ''}Basketball scorecard</title>
<style>
:root{{color-scheme:light;--ink:#1d2937;--muted:#5b6979;--red:#b71936;--line:#e1e5ea}}*{{box-sizing:border-box}}body{{margin:0;background:#f3f5f7;color:var(--ink);font:15px/1.5 system-ui,-apple-system,sans-serif}}main{{max-width:1240px;margin:auto;padding:40px 28px}}header{{border-top:5px solid var(--red);padding-top:24px}}h1{{font-size:38px;letter-spacing:-1.3px;margin:4px 0}}h2{{font-size:23px;margin:0 0 8px}}h3{{font-size:17px}}p{{margin:8px 0 16px}}.eyebrow{{text-transform:uppercase;letter-spacing:2px;color:var(--red);font-size:12px;font-weight:750}}.muted,small{{color:var(--muted)}}.cards{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:26px 0}}.card,section{{background:white;border:1px solid var(--line);border-radius:10px;padding:22px}}.card .value{{font-size:32px;font-weight:750;letter-spacing:-1px}}.card .label{{font-size:12px;text-transform:uppercase;color:var(--muted);letter-spacing:.5px}}section{{margin:18px 0}}.note{{background:#fff5e6;border-left:4px solid #b47b12;padding:13px 16px;border-radius:4px}}.takeaway{{font-size:17px;max-width:1000px}}.scroll{{overflow-x:auto}}table{{width:100%;border-collapse:collapse;margin-top:14px;font-variant-numeric:tabular-nums;font-size:13px}}th{{text-align:left;color:var(--muted);font-size:11px;text-transform:uppercase;letter-spacing:.3px;background:#f7f8fa}}th,td{{padding:10px 11px;border-bottom:1px solid var(--line);vertical-align:top}}td{{white-space:nowrap}}td:last-child{{white-space:normal;min-width:80px}}td:first-child{{font-weight:600}}td strong{{color:var(--red)}}tbody tr:hover{{background:#faf5f6}}svg{{width:100%;max-height:430px}}svg text{{font:12px system-ui}}details>summary{{cursor:pointer;font-weight:700}}details{{margin:16px 0}}a{{color:var(--red)}}.downloads{{display:flex;gap:18px;flex-wrap:wrap}}input,select{{font:inherit;padding:8px 12px;border:1px solid var(--line);border-radius:5px}}@media(max-width:760px){{main{{padding:24px 14px}}h1{{font-size:30px}}.cards{{grid-template-columns:repeat(2,1fr)}}section{{padding:16px}}.card .value{{font-size:26px}}}}
.chart-toggles{{display:flex;gap:8px;flex-wrap:wrap;margin:16px 0}}.chart-toggles button{{font:inherit;border:1px solid var(--line);border-radius:6px;background:white;color:var(--ink);padding:8px 16px;cursor:pointer}}.chart-toggles button[aria-pressed="true"]{{background:var(--red);border-color:var(--red);color:white}}.chart-toggles button:focus-visible{{outline:3px solid #b47b12;outline-offset:3px}}
</style><main><header><div class="eyebrow">Division I basketball · {esc(r['season'])}</div><h1>{esc(r['team'])} comparison scorecard</h1><p class="muted">Through {esc(r['as_of'])} · {esc(r['conference'])} · Regular-season DI games only</p></header>
{analysis_banner(r)}<div class="cards">'''+''.join(f'<div class="card"><div class="label">{esc(label)}</div><div class="value">{esc(value)}</div><small>{esc(note)}</small></div>' for label,value,note in cards)+f'''</div>
<p class="note">Rankings cover {r['eligible_teams']} eligible teams from this archive. They are not a complete official Division I ranking. Minimum: {r['minimum_games']} usable games and {r['minimum_coverage']:.0%} coverage of known completed DI games.</p>
<section><h2>What stands out</h2><p class="takeaway">{takeaway}</p>{table(['Venue','Record','Games'],venue_rows)}</section>
{scatter_section(r)}
{render_sections(r)}
<section><h2>Comparison scorecard</h2><p class="muted">Peer columns are equally weighted averages of team season rates. National peers: {r['cohorts']['national_peers']}; conference peers: {r['cohorts']['conference_peers']}. The target team is excluded from peer averages. Rank 1 is best; no rank is assigned to stylistic measures.</p>{table(['Metric',r['team'],'DI peers','Conference','Similar schedule','Rank'],metric_rows)}<details><summary>Similar schedule and pace peers</summary><p>{esc(', '.join(r['cohorts']['similar_schedule_peers']) or 'Not enough eligible peers')}</p><small>Ten nearest eligible peers by standardized fitted opponent strength and observed possessions per 40 minutes. Similarity is descriptive, not a causal control.</small></details></section>
{lineup_section(r)}
<section><h2>Game-by-game diagnostics</h2><p class="muted">Offense/defense are points per 100 estimated possessions. eFG edge is the team minus opponent percentage in percentage points. Flags identify large observed deficits, not estimated point contributions.</p>{table(['Date','Opponent','Venue','Result','Offense','Defense','eFG edge','Diagnostic flags'],game_rows)}
<details><summary>Opponent baselines and shooting scenarios</summary><p class="muted">Positive offense/defense differences are favorable. Each opponent's baseline excludes this game and uses its other DI games through the cutoff; at least three other usable games and the report's minimum known-schedule coverage are required. Scenario margin substitutes the same observed eligible-peer three-point percentage ({fmt(r['three_point_scenario_baseline'],'pct')}) for both teams, holding attempts and other scoring fixed. It is not a prediction.</p>{table(['Opponent','Other games','Opp coverage','Offense vs baseline','Defense vs baseline','Opponent eFG above baseline','Team 3P','Opp 3P','Scenario margin'],baseline_rows)}</details></section>
<section><h2>How sensitive is the picture?</h2><p class="muted">Largest-margin game: {esc(r['largest_margin_game']['opponent'])}, {esc(r['largest_margin_game']['date'])}, margin {r['largest_margin_game']['margin']:+}. Median game net efficiency: {r['median_game_net']:+.1f}.</p>{table(['Split','Games','Record','Net / 100','eFG%','Opp eFG%','3P%','Opp 3P%'],split_rows)}</section>
{player_section(r)}
<section><h2>Coverage and exclusions</h2><p>Only confirmed non-exhibition games against confirmed Division I opponents with consistent, complete box scores enter the analysis. Unknown classifications are excluded rather than guessed.</p>{table(['Excluded date','Opponent','Reason'],excluded_rows) if excluded_rows else '<p>No target games excluded.</p>'}
<details><summary>All {r['division_i_teams']} Division I teams and eligibility</summary><p><input id="team-filter" placeholder="Filter teams" aria-label="Filter coverage teams"></p><div id="coverage">{table(['Team','Usable','Known in view' if r.get('analysis_exclusions') else 'Known completed','Coverage','Eligible','Reason'],coverage_rows)}</div></details></section>
<section><h2>Methods and limits</h2><ul>{''.join('<li>'+esc(w)+'</li>' for w in r['warnings'])}</ul><p>Possessions = average of each side's FGA − offensive rebounds + turnovers + 0.475 × FTA. Pace adjusts for overtime. Season shooting rates use summed makes and attempts, not an average of game percentages. Regular-season game numbers restart after exclusions.</p><p>The additive offense/defense model adjusts for opponents and home/away/neutral venue using {r['model']['observations']} team-game observations. Team effects shrink toward the archive mean with a {r['model']['prior_games']:g}-game penalty; venue coefficient has a 20-observation penalty. Fitted home-court margin: {r['model'].get('home_margin_per_100',0):+.1f} points per 100 possessions. Adjusted ratings are an archive model, not KenPom ratings. Games with unknown venues do not enter the model.</p><p>Raw percentages and model values describe observed games, with early-season uncertainty. Shooting percentages alone cannot separate shot quality from shooting variation. Source JSON and per-game metadata links are preserved in the downloadable files.</p>
<details><summary>Metadata source warnings ({len(r['metadata_warnings'])})</summary><ul>{''.join('<li>'+esc(w)+'</li>' for w in r['metadata_warnings'])}</ul></details>
<div class="downloads"><a href="scorecard.csv">Scorecard CSV</a><a href="games.csv">Game diagnostics CSV</a><a href="coverage.csv">Coverage CSV</a><a href="scorecard.json">Full report JSON</a></div></section><p class="muted">Generated by mbb scorecard · Local Sidearm/WMT game archive</p></main>
<script>document.getElementById('team-filter').addEventListener('input',function(){{const q=this.value.toLowerCase();document.querySelectorAll('#coverage tbody tr').forEach(row=>{{row.hidden=!row.textContent.toLowerCase().includes(q)}})}});document.getElementById('player-split')?.addEventListener('change',function(){{document.querySelectorAll('.player-panel').forEach(panel=>{{panel.hidden=panel.dataset.split!==this.value}})}});document.getElementById('lineup-filter')?.addEventListener('input',function(){{const q=this.value.toLowerCase();document.querySelectorAll('#lineup-teams tbody tr').forEach(row=>{{row.hidden=!row.textContent.toLowerCase().includes(q)}})}});document.querySelectorAll('#efficiency-context .chart-toggles button').forEach(button=>{{button.addEventListener('click',()=>{{document.querySelectorAll('#efficiency-context .chart-toggles button').forEach(b=>b.setAttribute('aria-pressed',String(b===button)));document.querySelectorAll('.scatter-panel').forEach(panel=>{{panel.hidden=panel.dataset.split!==button.dataset.split}})}})}});</script></html>'''
    return h.replace('</html>',team_search.styles()+team_search.script()+chart_tooltips()+'</html>')
