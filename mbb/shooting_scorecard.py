"""Shooting distributions, exact scoring margins, and leave-one-game-out baselines."""
from mbb import team_baskets
import math
from statistics import mean,median


def ratio(a,b):
    return a/b if b else None


def wilson(made,attempted):
    """95% binomial reference interval, not a prediction interval for a game."""
    if not attempted:return None,None
    z=1.959963984540054;p=made/attempted;denom=1+z*z/attempted
    center=(p+z*z/(2*attempted))/denom
    half=z*math.sqrt(p*(1-p)/attempted+z*z/(4*attempted*attempted))/denom
    return max(0,center-half),min(1,center+half)


def distribution(profiles,manifest,target_id,eligible):
    metrics=[('three_pct','Three-point shooting',True,'pct'),
             ('opponent_three_pct','Opponent three-point shooting',False,'pct'),
             ('three_gap','Own minus opponent 3P%',True,'pp'),
             ('opponent_efg','Opponent effective FG%',False,'pct')]
    values={}
    for tid,p in profiles.items():
        values[tid]=dict(three_pct=p['three_pct'],opponent_three_pct=p['opp_three_pct'],
            three_gap=p['three_pct']-p['opp_three_pct'] if p['three_pct'] is not None and p['opp_three_pct'] is not None else None,
            opponent_efg=p['opp_efg'])
    conference=manifest[target_id].get('conference','')
    comparisons=[]
    for key,label,higher,kind in metrics:
        row=dict(metric=key,label=label,format=kind,higher_is_better=higher,team_value=values[target_id][key])
        for cohort,ids in [('national',eligible),('conference',{i for i in eligible if manifest[i].get('conference','')==conference})]:
            pool=[values[i][key] for i in ids if values[i][key] is not None]
            peers=[values[i][key] for i in ids if i!=target_id and values[i][key] is not None]
            value=values[target_id][key];rank=percentile=None
            if target_id in ids and value is not None and pool:
                rank=1+sum(v>value+1e-12 if higher else v<value-1e-12 for v in pool)
                percentile=100*(sum(v<value-1e-12 if higher else v>value+1e-12 for v in pool)+.5*sum(abs(v-value)<=1e-12 for v in pool))/len(pool)
            row.update({cohort+'_mean':mean(peers) if peers else None,cohort+'_median':median(peers) if peers else None,
                cohort+'_peers':len(peers),cohort+'_rank':rank,cohort+'_rank_teams':len(pool),cohort+'_percentile':percentile})
        comparisons.append(row)
    points=[]
    for tid in sorted(eligible|{target_id}):
        p=profiles[tid]
        if p['three_pct'] is None or p['opp_three_pct'] is None:continue
        points.append(dict(team_id=tid,team=manifest[tid]['team'],conference=manifest[tid].get('conference',''),
            aliases=manifest[tid].get('aliases',[]),
            eligible=tid in eligible,games=p['games'],three_made=p['three_made'],three_attempted=p['three_attempted'],
            opponent_three_made=p['opp_three_made'],opponent_three_attempted=p['opp_three_attempted'],**values[tid]))
    return dict(points=points,comparisons=comparisons)


def margin_breakdown(rows):
    games=[]
    for index,r in enumerate(rows,1):
        g=dict(game=index,date=r['Date'],opponent=r['Opponent'],result=r['W_L'],raw_file=r['URL'])
        for prefix,side in [('Team','team'),('Opponent','opponent')]:
            g[side+'_two_points']=2*(r[prefix+'FG']-r[prefix+'3P'])
            g[side+'_three_points']=3*r[prefix+'3P']
            g[side+'_free_throw_points']=r[prefix+'FT']
            g[side+'_score']=r[prefix+'Score']
            g[side+'_unassigned_points']=team_baskets.points(r,prefix)
        for component in ('two','three','free_throw','unassigned'):
            g[component+'_margin']=g['team_'+component+'_points']-g['opponent_'+component+'_points']
        g['margin']=g['team_score']-g['opponent_score']
        if g['margin']!=sum(g[k+'_margin'] for k in ('two','three','free_throw','unassigned')):
            raise ValueError('Scoring components do not reconcile with the final margin')
        games.append(g)
    summaries={}
    keys=['team_'+k+'_points' for k in ('two','three','free_throw','unassigned')]+['opponent_'+k+'_points' for k in ('two','three','free_throw','unassigned')]+['two_margin','three_margin','free_throw_margin','unassigned_margin','team_score','opponent_score','margin']
    for split in ('all','wins','losses'):
        chosen=[g for g in games if split=='all' or g['result']==('W' if split=='wins' else 'L')]
        summaries[split]=dict(split=split,games=len(chosen),**{k:sum(g[k] for g in chosen) for k in keys})
        summaries[split]['margin_per_game']=ratio(summaries[split]['margin'],len(chosen))
    return dict(games=games,summaries=summaries)


def expectations(rows,grouped,expected,min_coverage):
    games=[]
    for index,r in enumerate(rows,1):
        opponent=r['_opponent_id']
        others=[g for g in grouped[opponent] if g['_game_key']!=r['_game_key']]
        known=(expected.get(opponent,set())|{g['_game_key'] for g in grouped[opponent]})-{r['_game_key']}
        coverage=ratio(len(others),len(known))
        reason=[]
        if len(others)<3:reason.append('fewer than three other usable DI games')
        if coverage is None or coverage<min_coverage:reason.append('insufficient coverage of other known DI games')
        g=dict(game=index,date=r['Date'],opponent=r['Opponent'],opponent_id=opponent,result=r['W_L'],
            other_games=len(others),other_known_games=len(known),other_game_coverage=coverage,
            raw_file=r['URL'],baseline_sources=sorted({x['URL'] for x in others}))
        for side,baseline_prefix,actual_prefix in [('team','Opponent','Team'),('opponent','Team','Opponent')]:
            made=sum(x[baseline_prefix+'3P'] for x in others);attempts=sum(x[baseline_prefix+'3PA'] for x in others)
            reasons=reason+(['no other-game three-point attempts'] if not attempts else [])
            ready=not reasons;q=made/attempts if ready else None
            low,high=wilson(made,attempts) if ready else (None,None)
            actual_made=r[actual_prefix+'3P'];actual_attempts=r[actual_prefix+'3PA']
            expected_made=q*actual_attempts if ready else None
            fields=dict(actual_made=actual_made,actual_attempted=actual_attempts,actual_pct=ratio(actual_made,actual_attempts),
                baseline_made=made,baseline_attempted=attempts,baseline_pct=q,baseline_low=low,baseline_high=high,
                expected_made=expected_made,makes_above_baseline=actual_made-expected_made if ready else None,
                points_above_baseline=3*(actual_made-expected_made) if ready else None,
                available=ready,unavailable_reason='; '.join(reasons))
            g.update({side+'_'+k:v for k,v in fields.items()})
        games.append(g)
    summaries={}
    for side in ('team','opponent'):
        matched=[g for g in games if g[side+'_available']]
        actual=sum(g[side+'_actual_made'] for g in matched);attempts=sum(g[side+'_actual_attempted'] for g in matched)
        expected_made=sum(g[side+'_expected_made'] for g in matched)
        summaries[side]=dict(included_games=len(games),matched_games=len(matched),
            actual_made=actual if matched else None,actual_attempted=attempts if matched else None,
            actual_pct=ratio(actual,attempts) if matched else None,
            expected_made=expected_made if matched else None,baseline_pct=ratio(expected_made,attempts) if matched else None,
            makes_above_baseline=actual-expected_made if matched else None,
            points_above_baseline=3*(actual-expected_made) if matched else None,
            points_above_baseline_per_game=ratio(3*(actual-expected_made),len(matched)) if matched else None)
    return dict(games=games,summaries=summaries,minimum_other_games=3,minimum_other_coverage=min_coverage)


def build_analysis(grouped,profiles,manifest,target_id,eligible,expected,min_coverage):
    rows=sorted(grouped[target_id],key=lambda r:(r['Date'],r['_game_key']))
    return dict(distribution=distribution(profiles,manifest,target_id,eligible),
        scoring_margin=margin_breakdown(rows),expectations=expectations(rows,grouped,expected,min_coverage),
        notes=[
            'Shooting ranks cover eligible downloaded teams in this report, with rank 1 favorable. Peer means and medians exclude the target. Rates are unadjusted; shot volume determines point size. Opponent eFG% already includes three-point results and is not an independent shooting cost.',
            'Scoring margins are exact observed differences: two-point field goals × 2, three-point field goals × 3, and free throws. These components sum to the final margin. Rebounds and turnovers generate opportunities and are not added again as scoring components.',
            'Shooting baselines pool each opponent\'s other usable DI games through the report cutoff, excluding this matchup. Team shooting uses the opponent\'s other-game 3P% allowed; opponent shooting uses its other-game offensive 3P%. Baselines require at least three other games and the minimum known-schedule coverage, calculated after removing this matchup.',
            'Expected makes multiply each game\'s actual attempts by that matchup\'s other-game baseline rate. Aggregate expectations sum those values; actual aggregate makes and attempts cover only games with available baselines. Unavailable baselines are not filled with national averages or zero.',
            'Wilson 95% bands describe binomial uncertainty in the other-game baseline percentage, not a game prediction interval. Shots can be correlated within games; opponents, shooters, venues, shot quality, and game situations differ. Above-baseline scoring does not identify defensive responsibility, luck, or sustainable ability.',
            'All views respect the cutoff, classification rules, and intentional exclusions. Baselines use other games through the cutoff, including games after the matchup, and are descriptive rather than pregame forecasts.',
        ])
