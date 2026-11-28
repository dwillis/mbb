import csv
import json
from zipfile import ZipFile

from bs4 import BeautifulSoup
import pytest

from mbb import scorecard,site
from mbb.cli import main
from test_scorecard import archive,build


@pytest.fixture
def publication_inputs(archive,tmp_path):
    source=tmp_path/'reports'
    for exclusions,suffix in [([],''),([17],'without-alcorn')]:
        report=build(archive,min_games=1,exclude_opponent_ids=exclusions)
        report['archive_summary']={'directory':'/Users/example/private-archive'}
        report['metadata_warnings']=['Cached file:///Users/example/private/cache.json unavailable']
        if exclusions:report['full_report_url']='file:///Users/example/report.html'
        scorecard.write_report(report,source/'2026-27/maryland'/suffix)
    return source


def test_snapshot_and_build_need_only_saved_json_and_preserve_analysis(publication_inputs,tmp_path):
    snapshots=tmp_path/'snapshots';out=tmp_path/'published'
    site.snapshot(publication_inputs,snapshots,'2026-27')
    original=json.loads((publication_inputs/'2026-27/maryland/scorecard.json').read_text())
    saved=json.loads((snapshots/'2026-27/maryland/scorecard.json').read_text())
    assert 'archive_summary' not in saved and 'full_report_url' not in saved
    assert saved['summary']==original['summary']
    assert saved['scatter_splits']==original['scatter_splits']
    for path in snapshots.rglob('*.json'):
        assert 'file://' not in path.read_text() and '/Users/' not in path.read_text()
    result=site.build(snapshots,out,'2026-27')
    assert result['reports']==2 and result['links_checked']>70
    full=out/'2026-27/maryland';without=full/'without-alcorn-state'
    for folder,games in [(full,8),(without,7)]:
        r=json.loads((folder/'scorecard.json').read_text())
        assert r['summary']['games']==games
        assert len(list(csv.DictReader((folder/'games.csv').open())))==games
        assert (folder/'index.html').is_file() and not (folder/'report.html').exists()
        with ZipFile(folder/'downloads.zip') as bundle:
            assert 'games.csv' in bundle.namelist() and 'scorecard.json' in bundle.namelist()
            assert bundle.read('scorecard.json')==(folder/'scorecard.json').read_bytes()
        assert 'file://' not in (folder/'index.html').read_text()
    html=BeautifulSoup((without/'index.html').read_text(),'html.parser')
    assert html.select_one('#analysis-exclusion-note a')['href']=='../index.html'
    assert html.select_one('#efficiency-team-search') and html.select_one('#shooting-team-search')
    assert len(html.select('.publication-views a'))==2
    assert len(BeautifulSoup((out/'coverage/index.html').read_text(),'html.parser').select('#coverage-rows tr'))==len(saved['coverage'])
    # A repeat build removes stale generated output, without touching inputs.
    (out/'obsolete.html').write_text('old')
    site.build(snapshots,out,'2026-27')
    assert not (out/'obsolete.html').exists()
    assert json.loads((snapshots/'2026-27/maryland/scorecard.json').read_text())==saved


def test_builder_rejects_bad_snapshots_and_preserves_previous_site(publication_inputs,tmp_path):
    out=tmp_path/'published';site.build(publication_inputs,out,'2026-27')
    before=(out/'index.html').read_text()
    path=publication_inputs/'2026-27/maryland/without-alcorn/scorecard.json'
    r=json.loads(path.read_text());r['as_of']='2026-11-26';path.write_text(json.dumps(r))
    with pytest.raises(ValueError,match='cutoffs differ'):site.build(publication_inputs,out,'2026-27')
    assert (out/'index.html').read_text()==before
    with pytest.raises(ValueError,match='No scorecard'):site.build(publication_inputs,out,'2025-26')


def test_builder_rejects_output_overlaps_and_unrecognized_directories(publication_inputs,tmp_path):
    with pytest.raises(ValueError,match='separate'):site.build(publication_inputs,publication_inputs/'site','2026-27')
    with pytest.raises(ValueError,match='separate'):site.build(publication_inputs,publication_inputs.parent,'2026-27')
    unrelated=tmp_path/'unrelated';unrelated.mkdir();(unrelated/'notes.txt').write_text('keep')
    with pytest.raises(ValueError,match='unrecognized'):site.build(publication_inputs,unrelated,'2026-27')
    assert (unrelated/'notes.txt').read_text()=='keep'
    (unrelated/'build-info.json').write_text('{}')
    with pytest.raises(ValueError,match='unrecognized'):site.build(publication_inputs,unrelated,'2026-27')


@pytest.mark.parametrize('link',['missing.csv','/outside/index.html','file:///Users/example/game.json','../../escape.csv','#missing'])
def test_link_validation_catches_unpublishable_links(tmp_path,link):
    (tmp_path/'index.html').write_text(f'<a href="{link}">Link</a>')
    with pytest.raises(ValueError):site.validate_site(tmp_path)


def test_cli_can_snapshot_build_and_report_errors(publication_inputs,tmp_path,capsys):
    assert main(['site','snapshot','-s','2026-27','--source-dir',str(publication_inputs),'--out-dir',str(tmp_path/'inputs')])==0
    assert main(['site','build','-s','2026-27','--source-dir',str(tmp_path/'inputs'),'--out-dir',str(tmp_path/'site')])==0
    assert 'Built 2 scorecards' in capsys.readouterr().out
    assert main(['site','build','-s','2026-27','--source-dir',str(tmp_path/'missing')])==1
    assert 'No scorecard snapshots' in capsys.readouterr().err
