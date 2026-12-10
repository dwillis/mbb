"""Team comparison scorecards from classified, deduplicated Division I game logs."""
from mbb import team_baskets
from collections import Counter, defaultdict
from datetime import date
import csv
import json
import math
from pathlib import Path
import re
import unicodedata
from statistics import mean, median, pstdev

from mbb import logs, metadata, player_scorecard, lineup_scorecard, shooting_scorecard
from mbb.membership import normalize

# key, label, format, higher-is-better. Rates are fractions in JSON/CSV.
METRICS=[
 ('adj_offense','Adjusted offense','number',True),('adj_defense','Adjusted defense','number',False),
 ('adj_net','Adjusted net efficiency','number',True),
 ('offense','Offense / 100 possessions','number',True),('defense','Defense / 100 possessions','number',False),
 ('net','Net / 100 possessions','number',True),('pace','Possessions / 40 minutes','number',None),
 ('efg','Effective FG%','pct',True),('opp_efg','Opponent effective FG%','pct',False),
 ('turnover_rate','Turnover rate','pct',False),('forced_turnover_rate','Opponent turnover rate','pct',True),
 ('orb_pct','Offensive rebound share','pct',True),('opp_orb_pct','Opponent offensive rebound share','pct',False),
 ('fta_rate','FTA / FGA','pct',True),('opp_fta_rate','Opponent FTA / FGA','pct',False),
 ('two_pct','Two-point shooting','pct',True),('opp_two_pct','Opponent two-point shooting','pct',False),
 ('three_pct','Three-point shooting','pct',True),('opp_three_pct','Opponent three-point shooting','pct',False),
 ('three_share','Three-point attempt share','pct',None),('opp_three_share','Opponent three-point attempt share','pct',None),
 ('ft_pct','Free-throw shooting','pct',True),('margin','Scoring margin / game','number',True),
]


def ratio(a,b):
    return a/b if b else None


def validate_box(row):
    for p in ['Team','Opponent']:
        keys=['Score','FG','FGA','3P','3PA','FT','FTA','OffRebounds','DefRebounds','Turnovers']
        vals={k:row.get(p+k) for k in keys}
        if any(not isinstance(v,(int,float)) or not math.isfinite(v) or v<0 for v in vals.values()):
            return 'missing or invalid box-score totals'
        if not (vals['3P']<=vals['FG']<=vals['FGA'] and vals['3P']<=vals['3PA']<=vals['FGA'] and vals['FT']<=vals['FTA'] and vals['FG']-vals['3P']<=vals['FGA']-vals['3PA']):
            return 'inconsistent shooting totals'
        if 2*vals['FG']+vals['3P']+vals['FT']+team_baskets.points(row,p)!=vals['Score']:
            return 'score does not match shooting totals'
    return None


def possessions(row):
    def side(p):
        return row[p+'FGA']-row[p+'OffRebounds']+row[p+'Turnovers']+.475*row[p+'FTA']
    return (side('Team')+side('Opponent'))/2


def profile(rows):
    if not rows:
        return None
    def total(key):return sum(r[key] for r in rows)
    poss=sum(possessions(r) for r in rows)
    result={'games':len(rows),'wins':sum(r['TeamScore']>r['OpponentScore'] for r in rows),
        'losses':sum(r['TeamScore']<r['OpponentScore'] for r in rows),
        'possessions':poss,'offense':100*total('TeamScore')/poss,'defense':100*total('OpponentScore')/poss,
        'pace':40*poss/sum(r.get('_minutes',40) for r in rows),
        'margin':(total('TeamScore')-total('OpponentScore'))/len(rows),
        'team_unassigned_points':sum(team_baskets.points(r,'Team') for r in rows),
        'opponent_unassigned_points':sum(team_baskets.points(r,'Opponent') for r in rows)}
    result['net']=result['offense']-result['defense']
    for p,prefix,other in [('Team','','Opponent'),('Opponent','opp_','Team')]:
        fg,fga,th,tha,ft,fta=[total(p+k) for k in ['FG','FGA','3P','3PA','FT','FTA']]
        result.update({prefix+'efg':ratio(fg+.5*th,fga),prefix+'two_pct':ratio(fg-th,fga-tha),
            prefix+'three_pct':ratio(th,tha),prefix+'three_share':ratio(tha,fga),prefix+'ft_pct':ratio(ft,fta),
            prefix+'fta_rate':ratio(fta,fga),prefix+'orb_pct':ratio(total(p+'OffRebounds'),total(p+'OffRebounds')+total(other+'DefRebounds')),
            prefix+'three_made':th,prefix+'three_attempted':tha})
    result['turnover_rate']=total('TeamTurnovers')/poss
    result['forced_turnover_rate']=total('OpponentTurnovers')/poss
    return result


def fit_ratings(rows,prior_games=5.0):
    """Ridge additive offense/defense model, with a learned venue coefficient.

    Game-level points/100 = national mean + offense[team] + allowed[opponent]
    + venue_coefficient * (+1 home, -1 away, 0 neutral). Offense/allowed effects
    shrink toward zero with five game-equivalents of penalty. This is an
    archive-based descriptive model, not a reproduction of KenPom ratings.
    """
    observations=[]
    for row in rows:
        if row['HomeAway'] not in ['','@','N']:
            continue
        observations.append((row['_team_id'],row['_opponent_id'],
            1 if row['HomeAway']=='' else (-1 if row['HomeAway']=='@' else 0),
            100*row['TeamScore']/possessions(row)))
    if not observations:
        return {'ratings':{},'observations':0,'converged':False,'prior_games':prior_games}
    center=mean(o[3] for o in observations)
    offense_groups=defaultdict(list);defense_groups=defaultdict(list)
    for team,opp,venue,value in observations:
        offense_groups[team].append((opp,venue,value-center))
        defense_groups[opp].append((team,venue,value-center))
    ids=sorted(set(offense_groups)|set(defense_groups))
    offense=dict.fromkeys(ids,0.0);allowed=dict.fromkeys(ids,0.0);home=0.0
    converged=False
    for iteration in range(2000):
        change=0
        for team in ids:
            obs=offense_groups[team]
            value=sum(y-allowed[opp]-home*v for opp,v,y in obs)/(len(obs)+prior_games)
            change=max(change,abs(value-offense[team]));offense[team]=value
        for team in ids:
            obs=defense_groups[team]
            value=sum(y-offense[opp]-home*v for opp,v,y in obs)/(len(obs)+prior_games)
            change=max(change,abs(value-allowed[team]));allowed[team]=value
        value=sum(v*(y-center-offense[t]-allowed[o]) for t,o,v,y in observations)/(20+sum(v*v for _,_,v,_ in observations))
        change=max(change,abs(value-home));home=value
        if change<1e-8:
            converged=True;break
    return {'ratings':{t:{'adj_offense':center+offense[t],'adj_defense':center+allowed[t],
                'adj_net':offense[t]-allowed[t]} for t in ids},
            'mean_efficiency':center,'venue_coefficient':home,'home_margin_per_100':2*home,
            'prior_games':prior_games,'venue_penalty':20,'observations':len(observations),
            'iterations':iteration+1,'converged':converged}


def _cohort_mean(profiles,ids,metric):
    values=[profiles[i][metric] for i in ids if profiles[i].get(metric) is not None]
    return mean(values) if values else None


def scatter_splits(grouped,manifest,model,team_ids):
    """Split team effects with full-season opponent/venue effects held fixed.

    Apply the same five-game ridge prior to each split. This is a conditional
    team-effect estimate, not a new fit on a selected winners/losers network.
    """
    result={s:[] for s in ('all','wins','losses')}
    center=model['mean_efficiency'];prior=model['prior_games'];home=model['venue_coefficient']
    for tid in sorted(team_ids):
        if tid not in model['ratings']:continue
        rows=[r for r in grouped[tid] if r['HomeAway'] in ('','@','N')]
        for split,code in [('all',None),('wins','W'),('losses','L')]:
            chosen=[r for r in rows if code is None or r['W_L']==code]
            if not chosen:continue
            if split=='all':
                rating=model['ratings'][tid]
            else:
                offense=defense=0
                for r in chosen:
                    opp=model['ratings'][r['_opponent_id']]
                    venue=1 if r['HomeAway']=='' else (-1 if r['HomeAway']=='@' else 0)
                    poss=possessions(r)
                    offense+=100*r['TeamScore']/poss-opp['adj_defense']-home*venue
                    defense+=100*r['OpponentScore']/poss-opp['adj_offense']+home*venue
                rating={'adj_offense':center+offense/(len(chosen)+prior),
                        'adj_defense':center+defense/(len(chosen)+prior)}
                rating['adj_net']=rating['adj_offense']-rating['adj_defense']
            result[split].append(dict(team_id=tid,team=manifest[tid]['team'],
                conference=manifest[tid].get('conference',''),aliases=manifest[tid].get('aliases',[]),
                games=len(chosen),**rating))
    return result


def _coverage(rows,valid,excluded,manifest,expected,as_of,min_games,min_coverage):
    division_ids={i for i,t in manifest.items() if t.get('division')=='I'}
    available=defaultdict(set)
    for r in valid:available[r['_team_id']].add(r['_game_key'])
    out=[]
    for tid in sorted(division_ids,key=lambda i:manifest[i]['team']):
        known=expected.get(tid,set())|available[tid]
        complete=len(available[tid]);denom=len(known)
        reasons=[]
        if complete<min_games:reasons.append(f'fewer than {min_games} usable games')
        coverage=ratio(complete,denom)
        if coverage is None or coverage<min_coverage:reasons.append('insufficient coverage of known completed DI schedule')
        missing_venue=sum(r['_team_id']==tid and r['HomeAway']=='?' for r in valid)
        if missing_venue:reasons.append('unresolved venue metadata')
        out.append({'team_id':tid,'team':manifest[tid]['team'],'conference':manifest[tid].get('conference',''),
            'usable_games':complete,'known_completed_di_games':denom,'coverage':coverage,
            'eligible':not reasons,'reason':'; '.join(reasons),
            'excluded_games':sum(r['team_id']==tid for r in excluded),
            'missing_known_games':len(known-available[tid])})
    return out


def select_games(rows,manifest,as_of):
    valid=[];excluded=[]
    for r in rows:
        reason=None
        if r['Date']>as_of:reason='after cutoff'
        elif r.get('_exhibition') is True:reason='exhibition'
        elif r.get('_exhibition') is None:reason='unconfirmed game classification'
        elif r.get('_opponent_division')!='I':reason='opponent not confirmed Division I'
        else:reason=validate_box(r)
        if reason is None and possessions(r)<=0:reason='invalid estimated possessions'
        if reason:
            excluded.append({'team_id':r['_team_id'],'team':r['Team'],'date':r['Date'],
                'opponent':r['Opponent'],'reason':reason,'source':r['URL']})
        else:valid.append(r)
    return valid,excluded


def build_report(rows,manifest,meta,target_id,season,as_of,min_games=5,min_coverage=.8,exclude_opponent_ids=(),exclude_games=()):
    if min_games<1 or not 0<min_coverage<=1:
        raise ValueError('Minimum games must be positive and coverage must be in (0,1]')
    if target_id not in manifest or manifest[target_id].get('division')!='I':
        raise ValueError('The scorecard requires a confirmed Division I team for the requested season')
    valid,excluded=select_games(rows,manifest,as_of)
    original_valid=valid
    omitted_opponents=set(exclude_opponent_ids)
    intentional=[]
    for opponent in sorted(omitted_opponents):
        if opponent==target_id or opponent not in manifest or manifest[opponent].get('division')!='I':
            raise ValueError('An excluded opponent must be another confirmed Division I team')
        matches=[r for r in valid if r['_team_id']==target_id and r['_opponent_id']==opponent]
        if not matches:
            raise ValueError(f"No included regular-season DI games against {manifest[opponent]['team']} through {as_of}")
        intentional.extend(dict(game_key=r['_game_key'],date=r['Date'],opponent_id=opponent,
            opponent=r['Opponent'],team_score=r['TeamScore'],opponent_score=r['OpponentScore'],
            source=r['URL']) for r in matches)
    target_valid=[r for r in valid if r['_team_id']==target_id]
    for value in exclude_games:
        # A game is named by its archive key or its date; a team plays at most once a day.
        matches=[r for r in target_valid if value in (r['_game_key'],r['Date'])]
        if not matches:
            raise ValueError(f'No included regular-season DI game for {manifest[target_id]["team"]} matches {value} through {as_of}')
        intentional.extend(dict(game_key=r['_game_key'],date=r['Date'],opponent_id=r['_opponent_id'],
            opponent=r['Opponent'],team_score=r['TeamScore'],opponent_score=r['OpponentScore'],
            source=r['URL']) for r in matches if r['_game_key'] not in {g['game_key'] for g in intentional})
    omitted_keys={g['game_key'] for g in intentional}
    if omitted_keys:
        valid=[r for r in original_valid if r['_game_key'] not in omitted_keys]
        excluded.extend(dict(team_id=r['_team_id'],team=r['Team'],date=r['Date'],opponent=r['Opponent'],
            reason='intentional analysis exclusion',source=r['URL']) for r in original_valid if r['_game_key'] in omitted_keys)
    grouped=defaultdict(list)
    for row in valid:grouped[row['_team_id']].append(row)
    target_rows=sorted(grouped[target_id],key=lambda r:(r['Date'],r['_game_key']))
    if not target_rows:
        raise ValueError('No classified regular-season Division I games with complete box scores for this team')
    division_ids={i for i,t in manifest.items() if t.get('division')=='I'}
    expected_before=meta.expected(as_of,division_ids)
    expected={i:games-omitted_keys for i,games in expected_before.items()}
    coverage=_coverage(rows,valid,excluded,manifest,expected,as_of,min_games,min_coverage)
    if omitted_keys:
        available_before=defaultdict(set)
        for row in original_valid:available_before[row['_team_id']].add(row['_game_key'])
        for c in coverage:
            known=expected_before.get(c['team_id'],set())|available_before[c['team_id']]
            c['known_completed_di_games_before_exclusions']=len(known)
            c['analysis_excluded_games']=len(known&omitted_keys)
    coverage_by_id={r['team_id']:r for r in coverage}
    model=fit_ratings(valid)
    if not model['converged']:raise ValueError('Opponent-adjustment model did not converge')
    profiles={tid:profile(rs) for tid,rs in grouped.items()}
    for tid,p in profiles.items():p.update(model['ratings'].get(tid,{}))
    target=profiles[target_id]
    # Strength of schedule uses fitted opponent net ratings, not record alone.
    for tid,p in profiles.items():
        values=[model['ratings'][r['_opponent_id']]['adj_net'] for r in grouped[tid] if r['_opponent_id'] in model['ratings']]
        p['schedule_strength']=mean(values) if values else None
    eligible={r['team_id'] for r in coverage if r['eligible'] and r['team_id'] in profiles and r['team_id'] in model['ratings']}
    national=eligible-{target_id}
    conference={i for i in national if manifest[i].get('conference')==manifest[target_id].get('conference')}
    # Similar schedule/pace cohort, standardized within eligible peers.
    scales={k:pstdev([profiles[i][k] for i in national]) or 1 for k in ['pace','schedule_strength']} if national else {}
    similar=sorted(national,key=lambda i:(sum(((profiles[i][k]-target[k])/scales[k])**2 for k in scales),manifest[i]['team']))[:10]
    comparisons=[]
    target_eligible=target_id in eligible
    for metric,label,kind,higher in METRICS:
        value=target.get(metric);rank=percentile=None
        pool=[profiles[i][metric] for i in eligible if profiles[i].get(metric) is not None]
        if target_eligible and higher is not None and value is not None and pool:
            rank=1+sum(v>value if higher else v<value for v in pool)
            percentile=(sum(v<value if higher else v>value for v in pool)+.5*sum(v==value for v in pool))/len(pool)*100
        comparisons.append({'metric':metric,'label':label,'format':kind,'higher_is_better':higher,
            'team_value':value,'division_i_mean':_cohort_mean(profiles,national,metric),
            'conference_mean':_cohort_mean(profiles,conference,metric),
            'similar_schedule_mean':_cohort_mean(profiles,similar,metric),
            'rank':rank,'rank_teams':len(pool),'favorable_percentile':percentile})
    league_rows=[r for r in valid if r['_team_id'] in national]
    league=profile(league_rows) if league_rows else None
    baseline_three=league['three_pct'] if league else None
    diagnostics=[]
    for number,row in enumerate(target_rows,1):
        actual=profile([row]);opp=row['_opponent_id']
        other_games=[r for r in grouped[opp] if r['_game_key']!=row['_game_key']]
        opponent_coverage=coverage_by_id[opp]['coverage']
        baseline_ready=len(other_games)>=3 and opponent_coverage is not None and opponent_coverage>=min_coverage
        baseline=profile(other_games) if baseline_ready else None
        flags=[]
        efg_edge=actual['efg']-actual['opp_efg']
        turnover_edge=actual['forced_turnover_rate']-actual['turnover_rate']
        rebound_edge=actual['orb_pct']-actual['opp_orb_pct']
        ft_edge=actual['fta_rate']-actual['opp_fta_rate']
        if efg_edge<-.05:flags.append('shooting deficit')
        if turnover_edge<-.03:flags.append('turnover deficit')
        if rebound_edge<-.05:flags.append('offensive rebound deficit')
        if ft_edge<-.1:flags.append('free-throw opportunity deficit')
        scenario=None
        if baseline_three is not None:
            scenario=row['TeamScore']-row['OpponentScore']+3*(baseline_three*row['Team3PA']-row['Team3P'])-3*(baseline_three*row['Opponent3PA']-row['Opponent3P'])
        diagnostics.append({'game':number,'date':row['Date'],'opponent_id':opp,'opponent':row['Opponent'],
            'venue':{'':'Home','@':'Away','N':'Neutral','?':'Unknown'}[row['HomeAway']],
            'result':row['W_L'],'team_score':row['TeamScore'],'opponent_score':row['OpponentScore'],
            'team_unassigned_points':team_baskets.points(row,'Team'),
            'opponent_unassigned_points':team_baskets.points(row,'Opponent'),
            'possessions':possessions(row),'offense':actual['offense'],'defense':actual['defense'],'net':actual['net'],
            'efg':actual['efg'],'opponent_efg':actual['opp_efg'],'efg_edge':efg_edge,
            'turnover_edge':turnover_edge,'offensive_rebound_edge':rebound_edge,'free_throw_rate_edge':ft_edge,
            'team_three_made':row['Team3P'],'team_three_attempted':row['Team3PA'],
            'opponent_three_made':row['Opponent3P'],'opponent_three_attempted':row['Opponent3PA'],
            'opponent_other_games':len(other_games),'opponent_known_games':coverage_by_id[opp]['known_completed_di_games'],
            'opponent_coverage':opponent_coverage,'opponent_baseline_available':baseline_ready,
            'opponent_other_offense':baseline['offense'] if baseline else None,
            'opponent_other_defense':baseline['defense'] if baseline else None,
            'offense_vs_opponent_baseline':actual['offense']-baseline['defense'] if baseline else None,
            'defense_vs_opponent_baseline':baseline['offense']-actual['defense'] if baseline else None,
            'opponent_other_efg':baseline['efg'] if baseline else None,
            'opponent_efg_above_other_games':actual['opp_efg']-baseline['efg'] if baseline else None,
            'equal_three_pct_scenario_margin':scenario,'flags':'; '.join(flags) or 'no large four-factor deficit',
            'raw_file':row['URL'],'metadata_sources':row['_metadata_sources']})
    largest=max(target_rows,key=lambda r:abs(r['TeamScore']-r['OpponentScore']))
    splits={'all':profile(target_rows),'wins':profile([r for r in target_rows if r['W_L']=='W']),
        'losses':profile([r for r in target_rows if r['W_L']=='L']),
        'without_largest_margin_game':profile([r for r in target_rows if r is not largest])}
    model_public={k:v for k,v in model.items() if k!='ratings'}
    warnings=[
        'Comparisons use the downloaded archive, not a complete official national ranking.',
        'Known-schedule coverage is a lower-bound completeness check: unlisted or stale schedule games may still be missing.',
        'Early-season ratings shrink toward the archive average; the model is descriptive, not a forecast.',
        'Unbalanced early schedules and missing games can confound the fitted venue effect and team ratings; treat adjusted values as exploratory.',
        'Opponent baselines exclude this matchup and use other games through the report cutoff, not only games played beforehand.',
        'The equal-three-point-rate scenario holds attempts and all other scoring fixed; it is not an expected result or a luck estimate.',
    ]
    if omitted_keys:
        warnings.append('Sensitivity view: selected games are removed from both teams before refitting the model and recomputing all comparisons. Coverage denominators omit intentionally excluded games. Raw archive files remain unchanged.')
    if not target_eligible:warnings.append('Team fails comparison eligibility; its ranks and percentiles are suppressed.')
    if any(team_baskets.points(row) or team_baskets.points(row,'Opponent') for row in valid):
        warnings.append('Source-verified team baskets count toward scores and efficiency and are shown separately in scoring margins. Player shooting totals and reported attempts are unchanged; possession estimates still use reported attempts.')
    if len(eligible)<len(division_ids):warnings.append(f'{len(division_ids)-len(eligible)} Division I teams are ineligible for rankings due to coverage, game count, or venue metadata.')
    rotation_expected={i:set(games) for i,games in expected.items()}
    for row in rows:
        if row['Date']<=as_of and row.get('_exhibition') is False and row.get('_opponent_division')=='I':
            rotation_expected.setdefault(row['_team_id'],set()).add(row['_game_key'])
    rotation=lineup_scorecard.build_report(valid,manifest,season,target_id,rotation_expected,
        coverage_by_id,similar,min_games,min_coverage,excluded_game_keys=omitted_keys)
    chart_splits=scatter_splits(grouped,manifest,model,eligible|{target_id})
    shooting=shooting_scorecard.build_analysis(grouped,profiles,manifest,target_id,eligible,expected,min_coverage)
    return {'season':season,'as_of':as_of,'team_id':target_id,'team':manifest[target_id]['team'],
        'analysis_label':analysis_label(intentional,omitted_opponents,manifest),
        'analysis_exclusions':sorted(intentional,key=lambda g:(g['date'],g['game_key'])),
        'conference':manifest[target_id].get('conference',''),'summary':target,
        'venue_records':{name:profile([r for r in target_rows if r['HomeAway']==code]) for name,code in [('Home',''),('Away','@'),('Neutral','N'),('Unknown','?')]},
        'target_coverage':coverage_by_id[target_id],'eligible_teams':len(eligible),'division_i_teams':len(division_ids),
        'cohorts':{'national_peers':len(national),'conference_peers':len(conference),
                   'similar_schedule_peers':[manifest[i]['team'] for i in similar]},
        'minimum_games':min_games,'minimum_coverage':min_coverage,'comparisons':comparisons,
        'diagnostics':diagnostics,'splits':splits,
        'players':player_scorecard.build_player_report(target_rows,manifest,target_id,season),
        'lineup_stability':rotation,
        'shooting_analysis':shooting,
        'largest_margin_game':{'date':largest['Date'],'opponent':largest['Opponent'],'margin':largest['TeamScore']-largest['OpponentScore']},
        'median_game_net':median(profile([r])['net'] for r in target_rows),
        'three_point_scenario_baseline':baseline_three,'coverage':coverage,
        'excluded_games':[r for r in excluded if r['team_id']==target_id],
        'all_exclusion_counts':dict(Counter(r['reason'] for r in excluded)),
        'model':model_public,'warnings':warnings,'metadata_warnings':meta.warnings,
        'scatter':chart_splits['all'],'scatter_splits':chart_splits}


def analysis_label(intentional,omitted_opponents,manifest):
    if not intentional:return ''
    names=[manifest[i]['team'] for i in sorted(omitted_opponents)]
    names+=[f"{g['opponent']} ({g['date']})" for g in sorted(intentional,key=lambda g:(g['date'],g['game_key']))
        if g['opponent_id'] not in omitted_opponents]
    return 'Without '+', '.join(names)


def _slug(value):
    value=unicodedata.normalize('NFKD',value).encode('ascii','ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+','-',value).strip('-')


def variant_directory(report):
    """Name an exclusion view by its games: without-2026-11-16-alcorn-state."""
    games=sorted(report['analysis_exclusions'],key=lambda g:(g['date'],g['game_key']))
    return 'without-'+'-and-'.join(f"{g['date']}-{_slug(g['opponent'])}" for g in games)


def stale_variants(base,team_id,keep):
    """Saved exclusion views for this team that a fresh --each-game run did not write."""
    for folder in sorted(Path(base).glob('without-*')):
        path=folder/'scorecard.json'
        if folder.name in keep or not path.is_file():continue
        try:saved=json.loads(path.read_text())
        except ValueError:continue
        if saved.get('team_id')==team_id and saved.get('analysis_exclusions'):yield folder


def resolve_team(value,manifest):
    if str(value).isdigit() and int(value) in manifest:return int(value)
    matches=[i for i,t in manifest.items() if normalize(str(value)) in {normalize(t['team']),*[normalize(a) for a in t.get('aliases',[])]}]
    if len(matches)!=1:raise ValueError(f'Team is unknown or ambiguous: {value}')
    return matches[0]


def write_csv(path,rows):
    path=Path(path)
    with path.open('w',newline='') as file:
        fields=list(rows[0]) if rows else []
        writer=csv.DictWriter(file,fields);writer.writeheader()
        writer.writerows({k:json.dumps(v,ensure_ascii=False) if isinstance(v,(list,dict)) else v for k,v in row.items()} for row in rows)


def write_report(report,out_dir):
    from mbb.scorecard_report import render_html
    out=Path(out_dir);out.mkdir(parents=True,exist_ok=True)
    (out/'scorecard.json').write_text(json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False)+'\n')
    write_csv(out/'scorecard.csv',report['comparisons'])
    write_csv(out/'games.csv',report['diagnostics'])
    write_csv(out/'coverage.csv',report['coverage'])
    players=report['players']
    write_csv(out/'players.csv',[p for split in players['splits'].values() for p in split])
    write_csv(out/'player_games.csv',players['games'])
    write_csv(out/'player_reconciliation.csv',players['reconciliation'])
    write_csv(out/'lineup_stability.csv',report['lineup_stability']['teams'])
    write_csv(out/'lineup_games.csv',report['lineup_stability']['games'])
    shooting=report['shooting_analysis']
    write_csv(out/'shooting_teams.csv',shooting['distribution']['points'])
    write_csv(out/'shooting_comparisons.csv',shooting['distribution']['comparisons'])
    write_csv(out/'scoring_margins.csv',shooting['scoring_margin']['games'])
    write_csv(out/'scoring_margin_summary.csv',list(shooting['scoring_margin']['summaries'].values()))
    write_csv(out/'shooting_expectations.csv',shooting['expectations']['games'])
    write_csv(out/'shooting_expectation_summary.csv',[dict(side=side,**s) for side,s in shooting['expectations']['summaries'].items()])
    (out/'report.html').write_text(render_html(report))
    return out/'report.html'
