import hashlib
import copy
import json
import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import sync_open_access as sync

PDF=b'%PDF-licensed source'
ROW={'id':'C1234','key':'@Smith2024','title':'A study','doi':'10.1234/test','screening':[{'stage':'title_abstract','decision':'include'}]}
STATUS={'status':'available','source':{'licence':'cc-by','sha256':hashlib.sha256(PDF).hexdigest(),'bytes':len(PDF),'provider':'PMC'}}
class Store:
    def __init__(self,decisions=None):self.decisions=decisions or [];self.reads=0;self.exclude_on_download=False
    def entries(self,prefix):return [{'custom_metadata':d} for d in self.decisions]
    def decision(self,item):return item['custom_metadata']
    def call(self,*args):
        self.reads+=1
        if self.exclude_on_download:self.decisions=[{'stage':'title_abstract','decision':'exclude'}]
        return PDF

def test_only_current_kept_screening_decisions_qualify():
    assert sync.kept(ROW,[])
    assert not sync.kept(ROW,[{'stage':'title_abstract','decision':'pending'}])
    assert not sync.kept(ROW,[{'stage':'full_text','decision':'exclude'}])
    assert not sync.kept({'id':'PLE-0123456789abcdef'},[{'stage':'evidence_review','decision':'include'}])
    assert not sync.kept(dict(ROW,duplicate_of='C1233'),[])
    assert sync.kept(ROW,[{'stage':'evidence_review','decision':'exclude'}])

def test_names_keep_record_identity_and_registered_key():
    assert sync.filename(ROW)=='C1234_Smith2024.pdf'
    assert sync.filename({'id':'PLE-0123456789abcdef','authors':['Hébert, Jane'],'year':2022})=='PLE-0123456789abcdef_Hebert2022.pdf'
    assert '/' not in sync.filename(dict(ROW,key='../../bad/key'))

def test_copy_preserves_source_metadata_and_second_sync_does_not_download(tmp_path,monkeypatch):
    monkeypatch.setattr(sync.oa,'verify_pdf',lambda data:1)
    store=Store();folder=tmp_path/'incoming';papers=tmp_path/'papers'
    result=sync.sync_record(store,ROW,STATUS,folder,papers,execute=True)
    assert result['status']=='downloaded'
    assert (folder/'C1234_Smith2024.pdf').read_bytes()==PDF
    assert (folder/'C1234_Smith2024.source.json').is_file()
    assert sync.sync_record(store,ROW,STATUS,folder,papers,result,True)['status']=='already_synced'
    assert store.reads==1

def test_existing_working_original_is_reused_without_overwrite(tmp_path):
    papers=tmp_path/'papers';originals=papers/'_originals';originals.mkdir(parents=True)
    (papers/'C1234_Smith2024.pdf').write_bytes(b'OCR working version')
    (originals/'C1234_Smith2024.pdf').write_bytes(PDF)
    store=Store();result=sync.sync_record(store,ROW,STATUS,tmp_path/'incoming',papers,execute=True)
    assert result['status']=='already_in_papers' and store.reads==0
    assert (papers/'C1234_Smith2024.pdf').read_bytes()==b'OCR working version'

def test_changed_local_copy_is_never_overwritten(tmp_path):
    folder=tmp_path/'incoming';folder.mkdir();path=folder/'C1234_Smith2024.pdf';path.write_bytes(b'local work')
    store=Store();result=sync.sync_record(store,ROW,STATUS,folder,tmp_path/'papers',execute=True)
    assert result['status']=='local_copy_changed' and store.reads==0
    assert path.read_bytes()==b'local work'

def test_exclusion_during_download_does_not_create_local_copy(tmp_path,monkeypatch):
    monkeypatch.setattr(sync.oa,'verify_pdf',lambda data:1)
    store=Store();store.exclude_on_download=True;folder=tmp_path/'incoming'
    result=sync.sync_record(store,ROW,STATUS,folder,tmp_path/'papers',execute=True)
    assert result['status']=='not_kept' and not folder.exists()

def test_preview_does_not_download_or_create_directories(tmp_path):
    store=Store();folder=tmp_path/'incoming'
    result=sync.sync_record(store,ROW,STATUS,folder,tmp_path/'papers')
    assert result['status']=='would_download' and store.reads==0 and not folder.exists()

def test_bad_checksum_and_unlicensed_metadata_are_not_imported(tmp_path):
    status={'status':'available','source':dict(STATUS['source'],sha256='0'*64)}
    with pytest.raises(ValueError,match='checksum'):sync.sync_record(Store(),ROW,status,tmp_path/'incoming',tmp_path/'papers',execute=True)
    status['source']['licence']=None
    assert sync.sync_record(Store(),ROW,status,tmp_path/'incoming',tmp_path/'papers',execute=True)['status']=='no_collected_copy'
    assert not (tmp_path/'incoming').exists()

def test_prepared_source_is_recognised_without_matching_oa_bytes(tmp_path):
    papers=tmp_path/'papers';papers.mkdir()
    pdf=papers/'C1234_Smith2024.pdf';pdf.write_bytes(b'prepared source already extracted')
    store=Store()
    result=sync.sync_record(store,ROW,STATUS,tmp_path/'incoming',papers,execute=True)
    assert result['status']=='working_source_present' and store.reads==0
    assert result['local_source_sha256']==hashlib.sha256(pdf.read_bytes()).hexdigest()
    assert result['source']['sha256']!=result['local_source_sha256']
    assert not (tmp_path/'incoming').exists()

def test_registered_filename_alias_is_also_a_working_source(tmp_path):
    papers=tmp_path/'papers';papers.mkdir()
    pdf=papers/'renamed.pdf';pdf.write_bytes(b'working source')
    (papers/'.filename-aliases.json').write_text(json.dumps({'Smith2024.pdf':'renamed.pdf'}))
    result=sync.sync_record(Store(),ROW,STATUS,tmp_path/'incoming',papers,execute=True)
    assert result['status']=='working_source_present' and result['path']==str(pdf)

class ChapterStore(Store):
    def __init__(self,record):
        super().__init__([{'id':record['id'],'stage':'title_abstract','decision':'include','date':'2026-11-30'}])
        self.index={record['id']:copy.deepcopy(STATUS)}
        self.receipt_checks=0;self.import_etag='v1';self.ready=True
    def get(self,key,default=None):
        if key=='open-access/index.json':return copy.deepcopy(self.index)
        if key=='open-access/decisions-ready.json':return self.ready
        raise AssertionError(key)
    def entries(self,prefix):
        if prefix=='screening/':return [{'key':'screening/records.json','etag':self.import_etag}]
        if prefix!='open-access/decisions/':self.receipt_checks+=1
        return [{'key':f"open-access/decisions/{d['id']}/reviewer.json",'custom_metadata':d}
                for d in self.decisions if prefix=='open-access/decisions/' or prefix==f"open-access/decisions/{d['id']}/"]

def chapter_fixture(tmp_path,monkeypatch,chapter='aphasia'):
    id={'aphasia':'C1234','dysphagia':'DYS-0123456789abcdef','practice':'PLE-0123456789abcdef'}[chapter]
    row=dict(copy.deepcopy(ROW),id=id)
    rows=[row];store=ChapterStore(row);imports=[]
    monkeypatch.setattr(sync.oa,'R2',lambda bucket:store)
    def candidates(chapter,store):imports.append(chapter);return copy.deepcopy(rows)
    monkeypatch.setattr(sync.oa,'candidates',candidates)
    monkeypatch.setattr(sync.oa,'verify_pdf',lambda data:1)
    folder=tmp_path/'incoming';papers=tmp_path/'papers';papers.mkdir()
    def run(**kwargs):return sync.sync_chapter(chapter,folder,papers,**kwargs)
    return row,rows,store,folder,papers,run,imports

@pytest.mark.parametrize('chapter',['aphasia','dysphagia','practice'])
def test_repeat_run_skips_handled_records_and_retries_deleted_files(tmp_path,monkeypatch,chapter):
    row,rows,store,folder,papers,run,imports=chapter_fixture(tmp_path,monkeypatch,chapter)
    assert run(execute=True)==0 and store.reads==1
    checks=store.receipt_checks
    assert run(execute=True)==0 and store.reads==1 and store.receipt_checks==checks
    if chapter!='aphasia':assert len(imports)==1
    (folder/chapter/sync.filename(row)).unlink()
    assert run(execute=True)==0 and store.reads==2

def test_new_decision_is_processed_but_existing_copy_is_not_downloaded(tmp_path,monkeypatch):
    row,rows,store,folder,papers,run,imports=chapter_fixture(tmp_path,monkeypatch)
    run(execute=True);checks=store.receipt_checks
    store.decisions.append({'id':row['id'],'stage':'full_text','decision':'include','date':'2026-12-01'})
    run(execute=True)
    assert store.receipt_checks>checks and store.reads==1
    ledger=json.loads((folder/'aphasia/.open-access-sync.json').read_text())
    assert ledger['records'][row['id']]['status']=='already_synced'

def test_exclusion_is_not_hidden_by_incremental_cache(tmp_path,monkeypatch):
    row,rows,store,folder,papers,run,imports=chapter_fixture(tmp_path,monkeypatch)
    run(execute=True)
    store.decisions[0]['decision']='exclude'
    run(execute=True)
    ledger=json.loads((folder/'aphasia/.open-access-sync.json').read_text())
    assert ledger['records'][row['id']]['eligible'] is False
    assert store.reads==1 and (folder/'aphasia'/sync.filename(row)).exists()

def test_existing_working_papers_form_baseline_without_downloads(tmp_path,monkeypatch,capsys):
    row,rows,store,folder,papers,run,imports=chapter_fixture(tmp_path,monkeypatch)
    pdf=papers/sync.filename(row);pdf.write_bytes(b'prepared PDF')
    run(execute=True)
    assert store.reads==0 and store.receipt_checks==0
    assert '1 already handled; 0 new, changed or pending' in capsys.readouterr().out
    run(execute=True)
    assert store.receipt_checks==0
    run(execute=True,recheck=True)
    assert store.receipt_checks==1 and store.reads==0
    assert pdf.read_bytes()==b'prepared PDF'

def test_legacy_ledger_migrates_and_dry_run_does_not_change_it(tmp_path,monkeypatch):
    row,rows,store,folder,papers,run,imports=chapter_fixture(tmp_path,monkeypatch)
    path=folder/'aphasia';path.mkdir(parents=True)
    pdf=path/sync.filename(row);pdf.write_bytes(PDF)
    ledger=path/'.open-access-sync.json'
    ledger.write_text(json.dumps({'version':1,'chapter':'aphasia','records':{
        row['id']:{'status':'downloaded','path':str(pdf),'source':STATUS['source']}}}))
    original=ledger.read_bytes()
    run(execute=False)
    assert ledger.read_bytes()==original and store.reads==0
    run(execute=True)
    assert 'selection_fingerprint' in json.loads(ledger.read_text())['records'][row['id']]
    assert store.reads==0 and store.receipt_checks==0

def test_changed_imports_refresh_cached_candidates_and_preserve_exclusion(tmp_path,monkeypatch):
    row,rows,store,folder,papers,run,imports=chapter_fixture(tmp_path,monkeypatch,'dysphagia')
    run(execute=True)
    rows[0]['duplicate_of']='DYS-fedcba9876543210';store.import_etag='v2'
    run(execute=True);run(execute=True)
    ledger=json.loads((folder/'dysphagia/.open-access-sync.json').read_text())
    assert ledger['records'][row['id']]['eligible'] is False
    assert len(imports)==2 and store.reads==1

def test_newly_available_copy_needs_no_new_include(tmp_path,monkeypatch):
    row,rows,store,folder,papers,run,imports=chapter_fixture(tmp_path,monkeypatch)
    store.index[row['id']]['status']='not_found'
    run(execute=True);assert store.reads==0
    store.index[row['id']]['status']='available'
    run(execute=True);assert store.reads==1

def test_pending_downloads_are_retried_and_limit_does_not_consume_unchanged(tmp_path,monkeypatch):
    row,rows,store,folder,papers,run,imports=chapter_fixture(tmp_path,monkeypatch)
    run(execute=True)
    new=dict(copy.deepcopy(row),id='C5678');rows.append(new)
    store.index[new['id']]=copy.deepcopy(STATUS)
    store.decisions.append(dict(store.decisions[0],id=new['id']))
    download=store.call
    monkeypatch.setattr(store,'call',lambda *args:None)
    run(execute=True,limit=1)
    ledger=json.loads((folder/'aphasia/.open-access-sync.json').read_text())
    assert ledger['records'][new['id']]['status']=='copy_unavailable'
    monkeypatch.setattr(store,'call',download)
    run(execute=True,limit=1)
    assert store.reads==2

def test_changed_incoming_file_is_preserved_and_remembered(tmp_path,monkeypatch):
    row,rows,store,folder,papers,run,imports=chapter_fixture(tmp_path,monkeypatch)
    run(execute=True)
    pdf=folder/'aphasia'/sync.filename(row);pdf.write_bytes(b'local edits')
    run(execute=True);checks=store.receipt_checks
    run(execute=True)
    assert store.reads==1 and store.receipt_checks==checks and pdf.read_bytes()==b'local edits'
