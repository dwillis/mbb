"""Self-contained shooting visuals for the local scorecard."""
import math
from mbb.scorecard_report import esc,fmt,pp,table,count
from mbb import team_search


def buttons(group,options):
    labels={'shooting-cohort':'Shooting comparison group','scoring-split':'Games included in scoring breakdown','shooting-expectation':'Shooting comparison side'}
    return f'<div class="chart-toggles" role="group" aria-label="{esc(labels[group])}" data-shooting-controls="{group}">'+''.join(
        f'<button type="button" data-view="{key}" aria-pressed="{"true" if i==0 else "false"}" aria-controls="{group}-{key}">{esc(label)}</button>'
        for i,(key,label) in enumerate(options))+'</div>'


def panel(group,key,body,visible=False):
    return f'<div id="{group}-{key}" data-shooting-panel="{group}" data-view="{key}"'+('' if visible else ' hidden')+'>'+body+'</div>'


def plot(svg):
    return '<p class="shooting-scroll-hint">Swipe or scroll horizontally to see the full chart.</p><div class="shooting-plot">'+svg+'</div>'


def shooting_scatter(r,points,bounds,cohort='national'):
    if not points:return '<p>No eligible teams with both shooting rates available.</p>'
    low,high=bounds;left,top,width,height=68,24,780,290
    x=lambda v:left+(v-low)/(high-low)*width
    y=lambda v:top+(v-low)/(high-low)*height
    svg=['<svg viewBox="0 0 900 395" role="img" aria-label="Three-point shooting distribution. Own percentage increases right; opponent percentage increases down. Better shooting gaps are toward the upper right.">']
    ticks=round((high-low)/.05)
    for i in range(ticks+1):
        value=low+i*.05;cx=x(value);cy=y(value)
        svg.append(f'<line x1="{cx}" x2="{cx}" y1="{top}" y2="{top+height}" stroke="#e1e5ea"/><text x="{cx}" y="{top+height+23}" text-anchor="middle">{value:.0%}</text>')
        svg.append(f'<line x1="{left}" x2="{left+width}" y1="{cy}" y2="{cy}" stroke="#e1e5ea"/><text x="{left-12}" y="{cy+4}" text-anchor="end">{value:.0%}</text>')
    svg.append(f'<line x1="{x(low)}" y1="{y(low)}" x2="{x(high)}" y2="{y(high)}" stroke="#526273" stroke-dasharray="5 5"><title>Equal own and opponent accuracy</title></line>')
    max_attempts=max(p['three_attempted']+p['opponent_three_attempted'] for p in r['shooting_analysis']['distribution']['points'])
    for p in sorted(points,key=lambda p:(p['team_id']==r['team_id'],p['team'])):
        target=p['team_id']==r['team_id'];color='#b71936' if target else ('#b47b12' if p['conference']==r['conference'] else '#8997a6')
        radius=6 if target else 2+3*math.sqrt((p['three_attempted']+p['opponent_three_attempted'])/max_attempts)
        label=f"{p['team']}: own {p['three_made']}/{p['three_attempted']} ({p['three_pct']:.1%}); opponents {p['opponent_three_made']}/{p['opponent_three_attempted']} ({p['opponent_three_pct']:.1%}); gap {p['three_gap']*100:+.1f} pp; {p['games']} games"
        visible=cohort=='national' or p['conference']==r['conference'] or target
        names=' '.join([p['team'],*p.get('aliases',[])])
        svg.append(f'<circle data-team-id="{p["team_id"]}" data-team-name="{esc(p["team"])}" data-conference="{esc(p["conference"])}" data-search-names="{esc(names)}" data-base-visible="{str(visible).lower()}" data-base-fill="{color}" data-base-radius="{radius:.2f}" data-base-opacity="{1 if target else .6}"'+(' style="display:none"' if not visible else '')+f' cx="{x(p["three_pct"]):.2f}" cy="{y(p["opponent_three_pct"]):.2f}" r="{radius:.2f}" fill="{color}" opacity="{1 if target else .6}" tabindex="{0 if target else -1}" aria-label="{esc(label)}"><title>{esc(label)}</title></circle>')
        if target:
            # Keep the target label inside the plot near extreme values.
            dx=-10 if p['three_pct']>high-.07 else 10;anchor='end' if dx<0 else 'start'
            svg.append(f'<text x="{x(p["three_pct"])+dx:.2f}" y="{y(p["opponent_three_pct"])-10:.2f}" text-anchor="{anchor}" fill="#b71936" font-weight="700" data-reference-label style="pointer-events:none">{esc(p["team"])}</text>')
    svg.extend(['<text x="458" y="382" text-anchor="middle">Own 3P% · higher →</text>',
        '<text transform="translate(17 170) rotate(-90)" text-anchor="middle">Opponent 3P% · lower ↑</text>','</svg>'])
    return ''.join(svg)


def distribution_section(r):
    data=r['shooting_analysis']['distribution'];points=data['points']
    values=[p[k] for p in points for k in ('three_pct','opponent_three_pct')]
    low=max(0,math.floor((min(values)-.02)/.05)*.05) if values else 0
    high=min(1,math.ceil((max(values)+.02)/.05)*.05) if values else 1
    target=next((p for p in points if p['team_id']==r['team_id']),None)
    gap=next(x for x in data['comparisons'] if x['metric']=='three_gap')
    headline=(f"{esc(r['team'])}: {target['three_made']}/{target['three_attempted']} from three ({fmt(target['three_pct'],'pct')}), "
        f"versus {target['opponent_three_made']}/{target['opponent_three_attempted']} allowed ({fmt(target['opponent_three_pct'],'pct')}). "
        f"Shooting gap: <strong>{pp(target['three_gap'])}</strong>.") if target else 'Target shooting sample is unavailable.'
    if gap['national_rank'] is not None:headline+=f" Gap rank: <strong>{gap['national_rank']} / {gap['national_rank_teams']}</strong>."
    views=[]
    for key,label in [('national','All eligible teams'),('conference','Conference')]:
        selected=[p for p in points if key=='national' or p['conference']==r['conference']]
        views.append(panel('shooting-cohort',key,f'<p class="muted" data-shooting-count>{len(selected)} teams plotted · {esc(label)}</p>'+plot(shooting_scatter(r,points,(low,high),key)),key=='national'))
    rows=[]
    for c in data['comparisons']:
        f=lambda v:pp(v) if c['format']=='pp' else fmt(v,'pct')
        rank=lambda key:f"{c[key+'_rank']} / {c[key+'_rank_teams']}" if c[key+'_rank'] is not None else '—'
        rows.append([esc(c['label']),f(c['team_value']),f(c['national_mean'])+' / '+f(c['national_median']),rank('national'),
            fmt(c['national_percentile']/100 if c['national_percentile'] is not None else None,'pct'),
            f(c['conference_mean'])+' / '+f(c['conference_median']),rank('conference')])
    return f'''<section id="shooting-distribution"><h2>Shooting distribution</h2><p class="takeaway">{headline}</p>
<p class="muted">Better shooting gaps are toward the upper right. Red: {esc(r['team'])}; gold: conference peers; gray: other eligible teams. The dashed diagonal marks equal accuracy. Larger points represent more combined three-point attempts. Hover over a point for names, makes/attempts, and game counts; click or tap to keep details open, then press Escape or select elsewhere to dismiss.</p>
{team_search.controls(r['team'],r['team_id'])}
{buttons('shooting-cohort',[('national','All eligible teams'),('conference','Conference')])}{''.join(views)}
{table(['Metric',r['team'],'DI mean / median','DI rank','Favorable percentile','Conference mean / median','Conf rank'],rows)}
<p class="muted">Rank 1 is favorable; larger percentiles are favorable. Peer means and medians exclude the target. Percentages and gaps are raw observed results, not opponent-adjusted shooting talent. Only teams meeting this report's sample and coverage rules receive ranks; missing shooting rates are omitted. Opponent eFG% includes three-point results, so these measures overlap.</p>
<div class="downloads"><a href="shooting_teams.csv">Shooting distribution CSV</a><a href="shooting_comparisons.csv">Shooting ranks CSV</a></div></section>'''


COMPONENTS=[('two','Two-pointers','#376caa'),('three','Three-pointers','#88529e'),('free_throw','Free throws','#b47b12'),('unassigned','Verified team points','#008078')]


def margin_chart(games,limit):
    if not games:return '<p>No games in this split.</p>'
    left,right,center=190,815,502.5;half=(right-left)/2;top=30;row_height=44;height=top+row_height*len(games)+48
    x=lambda v:center+v/limit*half
    svg=[f'<svg class="shooting-tall-chart" viewBox="0 0 900 {height}" role="img" aria-label="Per-game scoring margins decomposed into two-point, three-point, free-throw, and verified team points. Black diamonds show the final margin.">']
    for value in (-limit,-limit/2,0,limit/2,limit):
        svg.append(f'<line x1="{x(value)}" x2="{x(value)}" y1="{top-10}" y2="{height-40}" stroke="{"#677789" if value==0 else "#e1e5ea"}"/><text x="{x(value)}" y="{height-20}" text-anchor="middle">{value:+.0f}</text>')
    for index,g in enumerate(games):
        y=top+index*row_height
        svg.append(f'<text x="{left-12}" y="{y+14}" text-anchor="end">{esc(g["opponent"])}</text>')
        positive=negative=0
        for key,label,color in COMPONENTS:
            v=g.get(key+'_margin',0);start=positive if v>=0 else negative;end=start+v
            if v>=0:positive=end
            else:negative=end
            svg.append(f'<rect x="{min(x(start),x(end)):.2f}" y="{y}" width="{abs(x(end)-x(start)):.2f}" height="22" fill="{color}"><title>{esc(g["opponent"])}: {label} {v:+}; {g["date"]}</title></rect>')
        cx=x(g['margin'])
        svg.append(f'<path d="M {cx} {y+5} l 5 6 l -5 6 l -5 -6 Z" fill="#162433" stroke="white" stroke-width="1"><title>Final margin {g["margin"]:+}</title></path><text x="{right+15}" y="{y+15}">{g["margin"]:+}</text>')
    return ''.join(svg)+f'<text x="{center}" y="{height-2}" text-anchor="middle">Points behind ← 0 → Points ahead</text></svg>'


def margin_section(r):
    data=r['shooting_analysis']['scoring_margin'];all_games=data['games']
    extent=max([sum(max(0,g.get(k+'_margin',0)) for k,_,_ in COMPONENTS) for g in all_games]+
               [sum(max(0,-g.get(k+'_margin',0)) for k,_,_ in COMPONENTS) for g in all_games]+[1])
    limit=max(10,math.ceil(extent/10)*10);views=[]
    for key,label in [('all','All games'),('wins','Wins'),('losses','Losses')]:
        s=data['summaries'][key];games=[g for g in all_games if key=='all' or g['result']==('W' if key=='wins' else 'L')]
        rows=[[name,count(s.get('team_'+c+'_points',0)),count(s.get('opponent_'+c+'_points',0)),f"{s.get(c+'_margin',0):+}"] for c,name,_ in COMPONENTS]
        rows.append(['Total',count(s['team_score']),count(s['opponent_score']),f"<strong>{s['margin']:+}</strong>"])
        body=f'<p role="status">{label} · {s["games"]} games · total margin {s["margin"]:+} · {fmt(s["margin_per_game"],signed=True)} per game</p>'
        body+=table(['Scoring source',r['team'],'Opponents','Point difference'],rows)+plot(margin_chart(games,limit))
        body+='<details><summary>Exact components by game</summary>'+table(['Date','Opponent','2P difference','3P difference','FT difference','Verified team points difference','Final margin'],[
            [esc(g['date']),esc(g['opponent']),f"{g['two_margin']:+}",f"{g['three_margin']:+}",f"{g['free_throw_margin']:+}",f"{g.get('unassigned_margin',0):+}",f"{g['margin']:+}"] for g in games])+'</details>'
        views.append(panel('scoring-split',key,body,key=='all'))
    legend=' '.join(f'<span class="shooting-legend"><i style="background:{color}"></i>{label}</span>' for _,label,color in COMPONENTS)
    return f'''<section id="scoring-margin"><h2>Scoring-margin breakdown</h2><p class="muted">Verified team-credited points are separate from player shooting totals; reported shooting attempts and possession estimates remain unchanged.</p><p>The exact difference in points scored on twos, threes, free throws, and verified team-credited baskets. These components sum to the final margin. Rebounds and turnovers help generate scoring opportunities and are not added again as points.</p>
{buttons('scoring-split',[('all','All games'),('wins','Wins'),('losses','Losses')])}
<p>{legend} <span class="shooting-legend">◆ Final margin</span></p>{''.join(views)}
<p class="muted">Positive components extend right; negative components extend left. Black diamonds mark the net result. The bar scale is fixed across splits; the table shows exact totals.</p>
<div class="downloads"><a href="scoring_margins.csv">Game scoring components CSV</a><a href="scoring_margin_summary.csv">Scoring split totals CSV</a></div></section>'''


def expectation_chart(games,side):
    matched=[g for g in games if g[side+'_available']]
    if not matched:return '<p>No matchups have sufficient other-game shooting data.</p>'
    left,width,top=190,605,25;rh=42;height=top+rh*len(matched)+45
    x=lambda v:left+width*v
    svg=[f'<svg class="shooting-tall-chart" viewBox="0 0 900 {height}" role="img" aria-label="Observed shooting percentages versus opponent other-game baselines. Bands describe baseline uncertainty, not a prediction interval.">']
    for value in (0,.2,.4,.6,.8,1):
        svg.append(f'<line x1="{x(value)}" x2="{x(value)}" y1="{top-10}" y2="{height-35}" stroke="#e1e5ea"/><text x="{x(value)}" y="{height-15}" text-anchor="middle">{value:.0%}</text>')
    for index,g in enumerate(matched):
        y=top+rh*index;pct=g[side+'_actual_pct'];baseline=g[side+'_baseline_pct']
        svg.append(f'<text x="{left-12}" y="{y+5}" text-anchor="end">{esc(g["opponent"])}</text><line x1="{x(g[side+"_baseline_low"])}" x2="{x(g[side+"_baseline_high"])}" y1="{y}" y2="{y}" stroke="#a2afbd" stroke-width="6"/>')
        svg.append(f'<circle cx="{x(baseline)}" cy="{y}" r="5" fill="white" stroke="#243447" stroke-width="2"><title>Other-game baseline {baseline:.1%}</title></circle>')
        if pct is not None:svg.append(f'<circle cx="{x(pct)}" cy="{y}" r="5" fill="#b71936"><title>Observed {g[side+"_actual_made"]}/{g[side+"_actual_attempted"]} ({pct:.1%})</title></circle>')
        svg.append(f'<text x="{left+width+15}" y="{y+5}">{g[side+"_actual_made"]}/{g[side+"_actual_attempted"]}</text>')
    return ''.join(svg)+'</svg>'


def expectations_section(r):
    data=r['shooting_analysis']['expectations'];views=[]
    for side,label in [('opponent','Opponents shooting'),('team',r['team']+' shooting')]:
        s=data['summaries'][side];rows=[]
        for g in data['games']:
            rows.append([esc(g['opponent']),f"{g[side+'_actual_made']}/{g[side+'_actual_attempted']}",
                fmt(g[side+'_baseline_pct'],'pct'),fmt(g[side+'_expected_made']),fmt(g[side+'_points_above_baseline'],signed=True),
                str(g['other_games']),fmt(g['other_game_coverage'],'pct'),esc(g[side+'_unavailable_reason'])])
        text=f"Matched sample: {s['matched_games']}/{s['included_games']} games. Actual makes {count(s['actual_made'])}; baseline makes {fmt(s['expected_made'])}; scoring above baseline {fmt(s['points_above_baseline'],signed=True)} points ({fmt(s['points_above_baseline_per_game'],signed=True)} per matched game)."
        meaning='Positive means opponents scored more from three than their other-game baseline implies.' if side=='opponent' else f"Positive means {r['team']} scored more from three than its opponents' other-game defense baseline implies."
        body=f'<p class="takeaway" role="status">{esc(text)}</p><p class="muted">{esc(meaning)}</p>'+plot(expectation_chart(data['games'],side))
        body+=table(['Opponent','Actual 3P','Other-game baseline','Baseline makes','Points above baseline','Other games','Other coverage','Unavailable reason'],rows)
        views.append(panel('shooting-expectation',side,body,side=='opponent'))
    return f'''<section id="shooting-expectations"><h2>Opponent-adjusted shooting expectations</h2>
<p>How did shooting compare with what these opponents did in their other DI games? Baseline makes use each game's actual attempt count. Opponent shooting uses their other-game offensive 3P%; {esc(r['team'])} shooting uses their other-game 3P% allowed.</p>
{buttons('shooting-expectation',[('opponent','Opponents shooting'),('team',r['team']+' shooting')])}
<p class="muted">Red dots: actual percentage; open circles: other-game baseline; gray bands: Wilson 95% baseline reference intervals. The bands are not prediction intervals for a game.</p>{''.join(views)}
<p class="note">These are descriptive, attempt-weighted comparisons, not forecasts or estimates of luck, defensive responsibility, or deserved wins. Other games include all usable games through the report cutoff, including later games. Baselines require at least {data['minimum_other_games']} other games and {data['minimum_other_coverage']:.0%} coverage of the other known DI schedule. Summary totals use only matched games; unavailable baselines remain unknown.</p>
<details><summary>Shooting methods and uncertainty</summary><ul>{''.join('<li>'+esc(n)+'</li>' for n in r['shooting_analysis']['notes'])}</ul></details>
<div class="downloads"><a href="shooting_expectations.csv">Matchup shooting baselines CSV</a><a href="shooting_expectation_summary.csv">Shooting baseline totals CSV</a></div></section>'''


def render_sections(r):
    if not r.get('shooting_analysis'):return ''
    return '''<style>.shooting-legend{display:inline-flex;align-items:center;gap:6px;margin-right:16px;font-size:13px}.shooting-legend i{width:11px;height:11px;display:inline-block;border-radius:2px}svg.shooting-tall-chart{max-height:none}.shooting-plot{overflow-x:auto}.shooting-plot svg{min-width:680px}.shooting-scroll-hint{display:none}@media(max-width:760px){.shooting-scroll-hint{display:block;color:#5b6979;font-size:12px}}#shooting-distribution circle:focus{stroke:#162433;stroke-width:2;outline:none}</style>'''+distribution_section(r)+margin_section(r)+expectations_section(r)+'''
<script>document.querySelectorAll('[data-shooting-controls]').forEach(group=>{group.querySelectorAll('button').forEach(button=>{button.addEventListener('click',()=>{group.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',String(b===button)));document.querySelectorAll('[data-shooting-panel="'+group.dataset.shootingControls+'"]').forEach(panel=>{panel.hidden=panel.dataset.view!==button.dataset.view})})})});</script>'''
