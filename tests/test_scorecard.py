import copy
import csv
import json
from pathlib import Path
import shutil
from unittest.mock import patch
import pytest
from mbb import logs,metadata,scorecard
from mbb.cli import main

FIXTURE=Path(__file__).parent/'fixtures/maryland_scorecard'


@pytest.fixture
def archive(tmp_path):
    for file in FIXTURE.glob('*.json'):
        if file.stem in ['metadata','teams']:
            shutil.copyfile(file,tmp_path/file.name)
        else:
            folder=tmp_path/'392-maryland/2026-27';folder.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(file,folder/file.name)
    manifest=logs.load_manifest(tmp_path,tmp_path/'teams.json','2026-27')
    meta=metadata.load_metadata('2026-27',manifest,tmp_path/'metadata.json')
    rows,_=logs.build_game_logs('2026-27','I',tmp_path,tmp_path/'teams.json',metadata=meta)
    return tmp_path,manifest,meta,rows


def build(archive,**kwargs):
    _,manifest,meta,rows=archive
    return scorecard.build_report(rows,manifest,meta,392,'2026-27','2026-11-27',**kwargs)


def test_metadata_exhibitions_and_three_neutral_games(archive):
    _,_,_,rows=archive
    maryland=[r for r in rows if r['_team_id']==392]
    assert len(maryland)==10
    assert {r['Opponent'] for r in maryland if r['GameType']=='EXH'}=={'Georgia Tech','West Virginia'}
    assert {r['Opponent'] for r in maryland if r['HomeAway']=='N' and r['GameType']!='EXH'}=={'Tennessee','San Diego State','Oregon'}
    report=build(archive)
    assert report['summary']['games']==8 and report['summary']['wins']==3 and report['summary']['losses']==5
    assert [g['game'] for g in report['diagnostics']]==list(range(1,9))
    assert report['venue_records']['Home']['wins']==3 and report['venue_records']['Home']['losses']==1
    assert report['venue_records']['Away']['losses']==1
    assert report['venue_records']['Neutral']['losses']==3
    assert len(report['excluded_games'])==2


def test_unknown_metadata_is_not_assumed_regular_or_home(archive):
    _,manifest,_,rows=archive
    unknown=copy.deepcopy(next(r for r in rows if r['_team_id']==392 and r['Opponent']=='Bucknell'))
    unknown['_exhibition']=None;unknown['_neutral']=None;unknown['HomeAway']='?'
    valid,excluded=scorecard.select_games([unknown],manifest,'2026-11-27')
    assert not valid and excluded[0]['reason']=='unconfirmed game classification'


def test_official_ids_are_not_mistaken_for_ncaa_institution_ids(archive):
    _,manifest,_,_=archive
    result=metadata.parse_official_schedule((FIXTURE/'official_schedule.html').read_text(),manifest[392],'2026-27',manifest,'https://official.example')
    assert result[0]['teams']==[255,392]  # Sidearm opponent id is 91, NCAA id is 255
    assert result[0]['exhibition'] is True and result[0]['neutral'] is True
    assert result[0]['provider_key']=='392/22455'


def test_stronger_metadata_wins_and_conflict_is_retained():
    a={'exhibition':True,'neutral':True,'priority':3,'sources':['official']}
    b={'exhibition':False,'neutral':False,'priority':1,'sources':['schedule']}
    for first,second in [(a,b),(b,a)]:
        result=metadata.merge(first,second)
        assert result['exhibition'] is True and result['neutral'] is True
        assert result['conflicts'] and set(result['sources'])=={'official','schedule'}


def test_espn_utc_schedule_maps_to_local_game_date():
    data=json.loads((Path(__file__).parent/'fixtures/espn_schedule.json').read_text())
    manifest={392:{'espn_id':'120'},83:{'espn_id':'2083'}}
    result=metadata.parse_espn_schedule(data,manifest,'2026-27','https://espn.example')
    assert result[0]['date']=='2026-11-02'
    assert result[0]['exhibition'] is False and result[0]['neutral'] is False


def test_weighted_shooting_rates_are_not_mean_game_percentages(archive):
    row=copy.deepcopy(next(r for r in archive[3] if r['_team_id']==392))
    a=copy.deepcopy(row);b=copy.deepcopy(row)
    a.update(TeamFG=10,TeamFGA=20,Team3P=0,Team3PA=5)
    b.update(TeamFG=20,TeamFGA=80,Team3P=0,Team3PA=15)
    p=scorecard.profile([a,b])
    assert p['efg']==pytest.approx(.30)
    assert p['efg']!=pytest.approx(.375)


def test_efficiency_uses_shared_possessions_and_overtime_adjusts_pace(archive):
    row=copy.deepcopy(next(r for r in archive[3] if r['_team_id']==392))
    poss=scorecard.possessions(row)
    p=scorecard.profile([row])
    assert p['offense']==pytest.approx(100*row['TeamScore']/poss)
    row['_minutes']=45
    assert scorecard.profile([row])['pace']==pytest.approx(40*poss/45)


def test_scatter_splits_use_each_teams_results_and_preserve_all_ratings(archive):
    from mbb.scorecard_report import scatter_section
    report=build(archive,min_games=1)
    data=report['scatter_splits']
    for point in data['all']:
        assert point['aliases']==archive[1][point['team_id']].get('aliases',[])
    assert data['all']==report['scatter']
    for split,expected in [('all',8),('wins',3),('losses',5)]:
        target=next(p for p in data[split] if p['team_id']==392)
        assert target['games']==expected
    target=next(p for p in data['all'] if p['team_id']==392)
    assert target['adj_offense']==report['summary']['adj_offense']
    assert target['adj_defense']==report['summary']['adj_defense']
    assert next(p for p in data['losses'] if p['team_id']==83)['games']==1
    assert not any(p['team_id']==83 for p in data['wins'])
    assert {p['team_id'] for p in data['wins']} <= {p['team_id'] for p in data['all']}
    from bs4 import BeautifulSoup
    dom=BeautifulSoup(scatter_section(report),'html.parser')
    assert [b.text for b in dom.select('.chart-toggles button')]==['All games','Wins','Losses']
    assert len(dom.select('.scatter-panel:not([hidden])'))==1
    assert dom.select_one('.scatter-panel:not([hidden])')['data-split']=='all'
    assert dom.select_one('#efficiency-team-search')['aria-controls']=='efficiency-team-results'
    assert dom.select_one('#efficiency-team-picker')['data-source']=='#scatter-all'
    for point in dom.select('circle'):
        assert point['data-team-name'] and point['data-search-names']
        assert point['data-base-fill']==point['fill']
    grids=[[str(line) for line in svg.select('line')] for svg in dom.select('svg')]
    assert grids[0]==grids[1]==grids[2]


def test_scatter_split_math_uses_fixed_opponent_venue_and_prior():
    def row(result,score,opp_score,venue):
        r={'W_L':result,'TeamScore':score,'OpponentScore':opp_score,'HomeAway':venue,'_opponent_id':2}
        for p in ['Team','Opponent']:r.update({p+'FGA':90,p+'OffRebounds':0,p+'Turnovers':10,p+'FTA':0})
        return r
    model={'mean_efficiency':100,'prior_games':5,'venue_coefficient':2,'ratings':{
        1:{'adj_offense':101,'adj_defense':99,'adj_net':2},
        2:{'adj_offense':110,'adj_defense':90,'adj_net':20}}}
    manifest={1:{'team':'Target'},2:{'team':'Opponent'}}
    rows=[row('W',120,100,''),row('L',80,110,'@'),row('W',10000,0,'?')]
    data=scorecard.scatter_splits({1:rows},manifest,model,{1})
    win=data['wins'][0];loss=data['losses'][0]
    assert win['games']==loss['games']==1
    assert win['adj_offense']==pytest.approx(100+(120-90-2)/6)
    assert win['adj_defense']==pytest.approx(100+(100-110+2)/6)
    assert loss['adj_offense']==pytest.approx(100+(80-90+2)/6)
    assert loss['adj_defense']==pytest.approx(100+(110-110-2)/6)
    assert data['all'][0]['adj_offense']==101
    neutral=scorecard.scatter_splits({1:[row('W',120,100,'N')]},manifest,model,{1})
    assert neutral['wins'][0]['adj_offense']==105
    assert neutral['losses']==[]


def test_chart_split_empty_target_is_explicit_and_cutoff_is_shared(archive):
    from bs4 import BeautifulSoup
    from mbb.scorecard_report import scatter_section
    _,manifest,meta,rows=archive
    report=scorecard.build_report(rows,manifest,meta,392,'2026-27','2026-11-03',min_games=1)
    assert next(p for p in report['scatter_splits']['wins'] if p['team_id']==392)['games']==1
    assert not any(p['team_id']==392 for p in report['scatter_splits']['losses'])
    dom=BeautifulSoup(scatter_section(report),'html.parser')
    assert 'Maryland: no usable games in this view.' in dom.select_one('#scatter-losses').text
    assert not dom.select('#scatter-losses circle[data-team-id="392"]')


def test_coverage_threshold_suppresses_target_rank(archive):
    root,manifest,meta,rows=archive
    extra={'date':'2026-11-25','teams':[83,392],'exhibition':False,'completed':True,'sources':['test']}
    new_meta=metadata.Metadata(list(meta.games.values())+[extra])
    report=scorecard.build_report(rows,manifest,new_meta,392,'2026-27','2026-11-27',min_coverage=1)
    assert report['target_coverage']['coverage']==pytest.approx(8/9)
    assert not report['target_coverage']['eligible']
    assert all(c['rank'] is None and c['favorable_percentile'] is None for c in report['comparisons'])


def test_peer_averages_exclude_target_and_style_has_no_rank(archive):
    report=build(archive,min_games=1)
    assert report['cohorts']['national_peers']==report['eligible_teams']-1
    assert report['team'] not in report['cohorts']['similar_schedule_peers']
    assert next(m for m in report['comparisons'] if m['metric']=='pace')['rank'] is None


def test_cutoff_excludes_later_games(archive):
    _,manifest,meta,rows=archive
    report=scorecard.build_report(rows,manifest,meta,392,'2026-27','2026-11-20')
    assert report['summary']['games']==5
    assert all(g['date']<='2026-11-20' for g in report['diagnostics'])


def test_bad_box_scores_are_excluded_not_silently_zero_filled(archive):
    row=copy.deepcopy(next(r for r in archive[3] if r['_team_id']==392 and r['_exhibition'] is False))
    row['TeamFTA']=None
    _,excluded=scorecard.select_games([row],archive[1],'2026-11-27')
    assert excluded[0]['reason']=='missing or invalid box-score totals'
    row['TeamFTA']=40;row['TeamScore']+=1
    assert scorecard.validate_box(row)=='score does not match shooting totals'


def test_model_recovers_offense_defense_and_venue_direction():
    rows=[];off={1:8,2:-8,3:0,4:0};allowed={1:-5,2:5,3:0,4:0}
    for a in off:
        for b in off:
            if a==b:continue
            for team,opp,v in [(a,b,1),(b,a,-1)]:
                row={'_team_id':team,'_opponent_id':opp,'HomeAway':'' if v==1 else '@','TeamScore':100+off[team]+allowed[opp]+2*v}
                for p in ['Team','Opponent']:
                    row.update({p+'FGA':90,p+'OffRebounds':0,p+'Turnovers':10,p+'FTA':0})
                rows.append(row)
    fit=scorecard.fit_ratings(rows)
    assert fit['converged']
    assert fit['ratings'][1]['adj_offense']>fit['ratings'][2]['adj_offense']
    assert fit['ratings'][1]['adj_defense']<fit['ratings'][2]['adj_defense']
    assert fit['ratings'][1]['adj_net']>fit['ratings'][2]['adj_net']
    assert fit['home_margin_per_100']>0


def test_opponent_baselines_exclude_the_matchup(archive):
    _,manifest,meta,rows=archive
    # Reuse observed Maryland-vs-Bucknell rows to create three other Bucknell games.
    game=next(r for r in rows if r['_team_id']==83 and r['_opponent_id']==392)
    added=[]
    for n in range(3):
        row=copy.deepcopy(game);row['_opponent_id']=746;row['Opponent']='Virginia';row['_game_key']=f'other-{n}';row['Date']=f'2026-11-{10+n}'
        added.append(row)
    report=scorecard.build_report(rows+added,manifest,meta,392,'2026-27','2026-11-27',min_games=1)
    diagnostic=next(g for g in report['diagnostics'] if g['opponent']=='Bucknell')
    assert diagnostic['opponent_other_games']==3
    assert diagnostic['opponent_other_offense']==pytest.approx(scorecard.profile(added)['offense'])


def test_cli_writes_html_csv_json_and_exact_eight_game_diagnostics(archive,tmp_path,capsys):
    root,_,_,_=archive
    output=tmp_path/'report'
    with patch('requests.get',side_effect=AssertionError('offline command attempted network')):
        result=main(['scorecard','-s','2026-27','--team','Maryland','--as-of','2026-11-27',
            '--data-dir',str(root),'--teams-file',str(root/'teams.json'),'--metadata-file',str(root/'metadata.json'),
            '--offline','--out-dir',str(output)])
    assert result==0
    assert 'Record 3–5' in capsys.readouterr().out
    report=json.loads((output/'scorecard.json').read_text())
    assert len(list(csv.DictReader((output/'games.csv').open())))==8
    assert len(list(csv.DictReader((output/'scorecard.csv').open())))==len(scorecard.METRICS)
    assert (output/'coverage.csv').exists()
    assert (output/'players.csv').exists() and (output/'player_games.csv').exists()
    assert len(list(csv.DictReader((output/'player_reconciliation.csv').open())))==8
    assert report['players']['included_games']==8
    assert (output/'lineup_stability.csv').exists()
    assert (output/'lineup_games.csv').exists()
    assert report['lineup_stability']['target']['included_games']==8
    assert report['lineup_stability']['target']['continuity'] is None  # compact fixture lacks minutes
    html=(output/'report.html').read_text()
    assert 'Maryland comparison scorecard' in html and '<svg' in html and 'Neutral' in html
    assert 'Lineup stability' in html and 'lineup_stability.csv' in html
    assert report['largest_margin_game']['opponent']=='Alcorn State'
    assert report['splits']['without_largest_margin_game']['games']==7


def test_player_breakdown_uses_same_cutoff_and_exhibition_exclusions(archive):
    root,manifest,meta,rows=archive
    from test_player_scorecard import sidearm_player
    for file in (root/'392-maryland/2026-27').glob('*.json'):
        data=json.loads(file.read_text())
        for block in data['Stats'].values():
            block['PlayerGroups']={'Players':{'Values':[sidearm_player()]}}
        file.write_text(json.dumps(data))
    report=scorecard.build_report(rows,manifest,meta,392,'2026-27','2026-11-20')
    player_games=report['players']['games']
    assert len(player_games)==5
    assert {g['opponent'] for g in player_games}=={'Bucknell','Georgetown','Virginia','Alcorn State','Wagner'}
    assert all(g['date']<='2026-11-20' for g in player_games)
    stability=report['lineup_stability']
    assert stability['target']['included_games']==5
    assert len(stability['games'])==4
    assert all(g['date']<='2026-11-20' for g in stability['games'])


def test_wrong_gender_schedule_cannot_supply_metadata(archive):
    _,manifest,_,_=archive
    html=(FIXTURE/'official_schedule.html').read_text().replace("Men's Basketball","Women's Basketball")
    with pytest.raises(ValueError,match='confirm'):
        metadata.parse_official_schedule(html,manifest[392],'2026-27',manifest,'https://official.example')
    data=json.loads((Path(__file__).parent/'fixtures/espn_schedule.json').read_text())
    data['team']['uid']='s:40~l:54~t:120'
    with pytest.raises(ValueError,match='men’s basketball'):
        metadata.parse_espn_schedule(data,manifest,'2026-27','https://espn.example')


def test_unknown_venue_excludes_comparison_eligibility(archive):
    _,manifest,meta,rows=archive
    rows=copy.deepcopy(rows)
    next(r for r in rows if r['_team_id']==392 and r['_exhibition'] is False)['HomeAway']='?'
    report=scorecard.build_report(rows,manifest,meta,392,'2026-27','2026-11-27')
    assert not report['target_coverage']['eligible']
    assert 'venue' in report['target_coverage']['reason']
    assert all(m['rank'] is None for m in report['comparisons'])


def test_exclude_opponent_recomputes_entire_view_and_refits_both_sides(archive):
    report=build(archive,exclude_opponent_ids=[17])
    full=build(archive)
    _,manifest,_,rows=archive
    valid,_=scorecard.select_games(rows,manifest,'2026-11-27')
    key=next(r['_game_key'] for r in valid if r['_team_id']==392 and r['_opponent_id']==17)
    expected=scorecard.fit_ratings([r for r in valid if r['_game_key']!=key])
    assert report['summary']['games']==7 and report['summary']['wins']==2 and report['summary']['losses']==5
    assert report['summary']['adj_net']==pytest.approx(expected['ratings'][392]['adj_net'])
    assert report['model']['observations']==full['model']['observations']-2
    assert report['summary']['net']==pytest.approx(full['splits']['without_largest_margin_game']['net'])
    assert report['target_coverage']['coverage']==1
    assert report['target_coverage']['known_completed_di_games']==7
    assert report['target_coverage']['known_completed_di_games_before_exclusions']==8
    assert report['target_coverage']['analysis_excluded_games']==1
    assert report['target_coverage']['missing_known_games']==0
    alcorn=next(t for t in report['coverage'] if t['team_id']==17)
    assert alcorn['analysis_excluded_games']==1
    assert report['analysis_exclusions'][0]['opponent']=='Alcorn State'
    assert all(g['opponent_id']!=17 for g in report['diagnostics'])
    assert len(report['players']['reconciliation'])==7
    assert all(g['opponent']!='Alcorn State' for g in report['players']['reconciliation'])
    assert next(p for p in report['scatter_splits']['all'] if p['team_id']==392)['games']==7
    assert next(p for p in report['scatter_splits']['wins'] if p['team_id']==392)['games']==2
    assert report['lineup_stability']['target']['analysis_excluded_pairs']==2
    assert all(g['game_key']!=key and g['previous_game_key']!=key for g in report['lineup_stability']['games'])


@pytest.mark.parametrize('opponent',[392,999999,255])
def test_invalid_or_unmatched_analysis_exclusion_is_an_error(archive,opponent):
    with pytest.raises(ValueError):build(archive,exclude_opponent_ids=[opponent])


def test_cli_exclusion_uses_separate_default_directory(archive,tmp_path,monkeypatch,capsys):
    root,_,_,_=archive
    monkeypatch.setattr('mbb.cli.GAMES_DIR',tmp_path/'games')
    base=tmp_path/'games/scorecards/2026-27/392-maryland'
    base.mkdir(parents=True);(base/'report.html').write_text('Original full report')
    result=main(['scorecard','-s','2026-27','--team','Maryland','--as-of','2026-11-27',
        '--exclude-opponent','Alcorn State','--offline','--data-dir',str(root),
        '--teams-file',str(root/'teams.json'),'--metadata-file',str(root/'metadata.json')])
    assert result==0 and 'Record 2–5' in capsys.readouterr().out
    assert (base/'report.html').read_text()=='Original full report'
    out=base/'without-17-alcorn-state'
    r=json.loads((out/'scorecard.json').read_text())
    assert r['summary']['games']==7
    assert len(list(csv.DictReader((out/'games.csv').open())))==7
    html=(out/'report.html').read_text()
    assert 'Without Alcorn State' in html and 'analysis-exclusion-note' in html
    assert 'Open the full report' in html and r['full_report_url']==(base/'report.html').as_uri()


def test_three_point_player_tables_and_exports_follow_excluded_game_selection(archive,tmp_path):
    from test_player_scorecard import sidearm_player
    from bs4 import BeautifulSoup
    root,_,_,_=archive
    for file in (root/'392-maryland/2026-27').glob('*.json'):
        d=json.loads(file.read_text())
        for block in d['Stats'].values():
            block['PlayerGroups']={'Players':{'Values':[sidearm_player()]}}
        file.write_text(json.dumps(d))
    r=build(archive,exclude_opponent_ids=[17])
    out=tmp_path/'threes';scorecard.write_report(r,out)
    players=list(csv.DictReader((out/'players.csv').open()))
    p=next(p for p in players if p['split']=='all')
    assert int(p['three_made'])==14 and int(p['three_attempted'])==28
    assert float(p['three_pct'])==.5
    games=list(csv.DictReader((out/'player_games.csv').open()))
    assert len(games)==7 and all(g['opponent']!='Alcorn State' for g in games)
    assert all(float(g['three_pct'])==.5 for g in games)
    checks=list(csv.DictReader((out/'player_reconciliation.csv').open()))
    assert all('three_made_gap' in c and 'three_attempted_complete' in c for c in checks)
    dom=BeautifulSoup((out/'report.html').read_text(),'html.parser')
    assert len([h for h in dom.select('#players h3') if h.text.startswith('Three-point shooting')])==3
    assert '3P%' in dom.select_one('#players details table').text


def test_excluding_one_game_by_date_or_key_matches_opponent_exclusion(archive):
    by_opponent=build(archive,exclude_opponent_ids=[17])
    by_date=build(archive,exclude_games=['2026-11-16'])
    by_key=build(archive,exclude_games=[by_opponent['analysis_exclusions'][0]['game_key']])
    for report in (by_date,by_key):
        assert report['summary']==by_opponent['summary']
        assert report['comparisons']==by_opponent['comparisons']
        assert report['analysis_exclusions']==by_opponent['analysis_exclusions']
        assert report['analysis_label']=='Without Alcorn State (2026-11-16)'
    assert scorecard.variant_directory(by_date)=='without-2026-11-16-alcorn-state'
    assert by_opponent['analysis_label']=='Without Alcorn State'


@pytest.mark.parametrize('game',['2026-11-15','2026-11-30','not-a-game'])
def test_unmatched_game_exclusion_is_an_error(archive,game):
    with pytest.raises(ValueError,match='No included'):build(archive,exclude_games=[game])


def test_cli_each_game_writes_one_view_per_game_and_replaces_stale_views(archive,tmp_path,monkeypatch,capsys):
    root,_,_,_=archive
    monkeypatch.setattr('mbb.cli.GAMES_DIR',tmp_path/'games')
    base=tmp_path/'games/scorecards/2026-27/392-maryland'
    stale=base/'without-17-alcorn-state';stale.mkdir(parents=True)
    (stale/'scorecard.json').write_text(json.dumps({'team_id':392,'analysis_exclusions':[{'game_key':'x'}]}))
    unrelated=base/'without-notes';unrelated.mkdir();(unrelated/'notes.txt').write_text('keep')
    args=['scorecard','-s','2026-27','--team','Maryland','--as-of','2026-11-27','--offline','--data-dir',str(root),
        '--teams-file',str(root/'teams.json'),'--metadata-file',str(root/'metadata.json')]
    assert main(args+['--each-game'])==0
    full=json.loads((base/'scorecard.json').read_text())
    views=sorted(p.parent.name for p in base.glob('without-*/scorecard.json'))
    assert len(views)==full['summary']['games']==8
    assert 'without-2026-11-16-alcorn-state' in views and not stale.exists()
    assert (unrelated/'notes.txt').read_text()=='keep'
    view=json.loads((base/'without-2026-11-16-alcorn-state/scorecard.json').read_text())
    assert view['summary']['games']==7 and view['full_report_url']==(base/'report.html').resolve().as_uri()
    assert 'Removed stale exclusion view' in capsys.readouterr().err
    assert main(args+['--each-game','--exclude-game','2026-11-16'])==1
