import copy
import csv
import json
from unittest.mock import patch

import pytest

from mbb import metadata,players
from mbb.cli import main
from test_player_scorecard import game,payload,sidearm_player

MANIFEST={392:{'team':'Maryland','division':'I','conference':'Test'},
          1:{'team':'Opponent','division':'I','conference':'Test'},
          3:{'team':'No data','division':'I','conference':'Test'},
          4:{'team':'Division II','division':'II'}}


def row(tmp_path,day=1,**changes):
    raw=changes.pop('raw',None)
    r=game(tmp_path,raw,Date=f'2026-11-{day:02}',**changes)
    r.update(_team_id=392,_opponent_id=1,_game_key=metadata.key(r['Date'],392,1),
        _exhibition=False,_opponent_division='I',_minutes=40,
        Team='Maryland',W_L='W',TeamScore=14,TeamFT=0,TeamFTA=0,TeamOffRebounds=1,TeamDefRebounds=4,
        OpponentScore=11,OpponentFG=5,OpponentFGA=10,Opponent3P=1,Opponent3PA=3,
        OpponentFT=0,OpponentFTA=0,OpponentOffRebounds=1,OpponentDefRebounds=4,OpponentTurnovers=2)
    return r


def build(rows,meta=None,**kwargs):
    return players.build_report(rows,MANIFEST,meta or metadata.Metadata([]),'2000-01','2026-11-27',**kwargs)


def test_threshold_is_inclusive_and_applied_after_full_team_denominator(tmp_path):
    rows=[row(tmp_path,d) for d in range(1,6)]
    # A sixth game has no player box score, but its four team attempts still count.
    rows.append(row(tmp_path,6,raw={'Game':{}}))
    r=build(rows,min_three_attempts=20)
    assert r['division_i_teams']==r['selected_teams']==3
    assert len(r['players'])==1
    p=r['players'][0]
    assert p['three_attempted']==20 and p['team_three_attempted']==24
    assert p['three_attempted_share']==pytest.approx(20/24)
    assert p['team_games']==6 and p['games']==5
    assert p['team_three_reconciled_games']==5 and not p['team_three_point_complete']
    assert len(build(rows,min_three_attempts=21)['players'])==0
    assert build(rows,require_complete_threes=True)['players']==[]


def test_small_attempt_players_remain_in_denominator_even_when_filtered(tmp_path):
    low=sidearm_player(Uni='3',Name='Small Sample',Fgam='0-1',Tpam='0-1',Turnovers='0',PersonalFouls='0')
    rows=[row(tmp_path,d,raw=payload([sidearm_player(),low]),TeamFGA=11,Team3PA=5) for d in range(1,4)]
    r=build(rows,min_three_attempts=10)
    assert len(r['players'])==1
    p=r['players'][0]
    assert p['three_attempted']==12 and p['team_three_attempted']==15
    assert p['three_attempted_share']==.8 and p['team_three_point_complete']
    assert p['three_pct']==.5
    assert all(p['team_id']!=4 for p in r['players'])


def test_cutoff_exhibitions_unknown_classification_and_non_di_are_excluded(tmp_path):
    a=row(tmp_path);b=row(tmp_path,2);b['_exhibition']=True
    c=row(tmp_path,3);c['_exhibition']=None
    d=row(tmp_path,4);d['_opponent_division']='II'
    e=row(tmp_path,28)
    r=build([a,b,c,d,e],min_three_attempts=0)
    assert r['players'][0]['team_games']==1
    assert r['players'][0]['three_attempted']==4
    assert len(r['excluded_games'])==4


def test_split_uses_all_team_split_games_and_full_season_schedule_coverage(tmp_path):
    a=row(tmp_path);b=row(tmp_path,2);b.update(TeamScore=10,TeamFG=4,W_L='L')
    meta=metadata.Metadata([dict(date=f'2026-11-{d:02}',teams=[1,392],completed=True,exhibition=False) for d in [1,2,3]])
    r=build([a,b],meta,min_three_attempts=0,split='losses')
    p=r['players'][0]
    assert p['team_games']==1 and p['team_season_games']==2 and p['team_known_games']==3
    assert p['team_coverage']==pytest.approx(2/3)
    assert p['three_attempted']==p['team_three_attempted']==4
    assert build([a,b],meta,min_three_attempts=0,min_coverage=.8)['players']==[]


def test_team_filter_and_invalid_arguments(tmp_path):
    rows=[row(tmp_path)]
    assert build(rows,min_three_attempts=0,team_ids={392})['selected_teams']==1
    for kwargs in [dict(min_three_attempts=-1),dict(min_coverage=1.1),dict(team_ids={4}),dict(sort='bad')]:
        with pytest.raises(ValueError):build(rows,**kwargs)


def test_equal_names_on_different_teams_are_not_merged_and_sort_is_descending(tmp_path):
    a=row(tmp_path)
    b=copy.deepcopy(a);b['_team_id']=1;b['_opponent_id']=392;b['Team']='Opponent'
    # Same name, different team identity in a separate raw file.
    d=payload();d['Game']['VisitingTeam']['Name']='Opponent';d['Game']['HomeTeam']['Name']='Maryland'
    path=tmp_path/'opponent.json';path.write_text(json.dumps(d));b['URL']=path.as_uri()
    b['Team3PA']=8;b['TeamFGA']=14
    r=build([a,b],min_three_attempts=0)
    assert len(r['players'])==2
    assert r['players'][0]['team_id']==392
    assert [p['three_attempted_share'] for p in r['players']]==[1,.5]
    assert len({p['player_id'] for p in r['players']})==2


def test_empty_export_has_stable_schema_and_coverage_includes_missing_teams(tmp_path):
    r=build([row(tmp_path)],min_three_attempts=100)
    path=tmp_path/'empty.csv';players.write_report(r,path)
    with path.open() as f:
        reader=csv.DictReader(f)
        assert tuple(reader.fieldnames)==players.FIELDS and list(reader)==[]
    assert len(list(csv.DictReader(path.with_suffix('.coverage.csv').open())))==3
    assert json.loads(path.with_suffix('.report.json').read_text())['qualifying_players']==0


@pytest.mark.parametrize('format',['json','csv'])
def test_cli_players_writes_csv_and_json_offline(tmp_path,capsys,format):
    rows=[row(tmp_path,d) for d in range(1,4)]
    out=tmp_path/'players.csv'
    with patch('mbb.logs.load_manifest',return_value=MANIFEST), \
         patch('mbb.logs.build_game_logs',return_value=(rows,{'rows':3})), \
         patch('mbb.metadata.load_metadata',return_value=metadata.Metadata([])), \
         patch('requests.get',side_effect=AssertionError('offline command attempted network')):
        code=main(['players','-s','2026-27','--as-of','2026-11-27','--min-3pa','12','--out',str(out),'--offline','--format',format])
    text=capsys.readouterr().out
    assert code==0
    if format=='json':assert json.loads(text)['qualifying_players']==1
    else:assert len(list(csv.DictReader(text.splitlines())))==1
    assert len(list(csv.DictReader(out.open())))==1
    assert out.exists() and out.with_suffix('.coverage.csv').exists()
