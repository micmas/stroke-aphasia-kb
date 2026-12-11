import copy
import io
import json
import sys
import zipfile
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import collect_open_access as oa

class Store:
    conditional_writes=True
    def __init__(self,blocks):self.blocks=iter(blocks);self.files={};self.deleted=[]
    def blocked(self,id):return next(self.blocks)
    def delete(self,key):self.deleted.append(key);self.files.pop(key,None)
    def call(self,method,key,data=None,**kwargs):self.files[key]=data

def test_exclusion_during_upload_removes_bytes_and_keeps_source_receipt(monkeypatch):
    monkeypatch.setattr(oa,'retrieve',lambda r:(b'%PDF-source',{'sha256':'receipt','licence':'cc-by'},[]))
    store=Store([False,False,True])
    result=oa.collect_one(store,{'id':'C1234'})
    assert result['status']=='excluded'
    assert result['source']['sha256']=='receipt'
    assert store.files=={}
    assert store.deleted==['open-access/pdf/C1234.pdf']

def test_excluded_candidates_are_never_fetched(monkeypatch):
    monkeypatch.setattr(oa,'retrieve',lambda r:pytest.fail('Excluded paper downloaded'))
    store=Store([])
    result=oa.collect_one(store,{'id':'C1234','excluded':True},{'source':{'sha256':'existing'}})
    assert result['status']=='excluded' and result['source']['sha256']=='existing'

def test_available_copy_records_provenance_and_bytes(monkeypatch):
    monkeypatch.setattr(oa,'retrieve',lambda r:(b'%PDF-source',{'sha256':'receipt','licence':'cc-by'},[]))
    store=Store([False,False,False]);result=oa.collect_one(store,{'id':'C1234'})
    assert result['status']=='available'
    assert store.files=={'open-access/pdf/C1234.pdf':b'%PDF-source'}

def test_missing_copy_and_temporary_failure_are_distinct(monkeypatch):
    monkeypatch.setattr(oa,'retrieve',lambda r:(None,None,[]))
    assert oa.collect_one(Store([False]),{'id':'C1234'})['status']=='not_found'
    monkeypatch.setattr(oa,'retrieve',lambda r:(None,None,['HTTPError']))
    assert oa.collect_one(Store([False]),{'id':'C1234'})['status']=='retry'

def test_licences_and_pdf_validation():
    assert oa.licence('CC BY-NC-ND')=='cc-by-nc-nd'
    assert oa.licence('https://creativecommons.org/licenses/by/4.0/')=='cc-by'
    assert oa.licence('https://creativecommons.org/publicdomain/zero/1.0/')=='cc0'
    for value in ('publisher-specific','TDM','unknown','not-cc-by',None):assert oa.licence(value) is None
    with pytest.raises(ValueError):oa.verify_pdf(b'<html>not a PDF</html>'*100)

def test_download_rejects_local_hosts_credentials_and_redirects(monkeypatch):
    for url in ('file:///etc/passwd','http://example.org/p.pdf','https://user:secret@example.org/p.pdf'):
        with pytest.raises(ValueError):oa.safe_url(url)
    monkeypatch.setattr(oa.socket,'getaddrinfo',lambda *a,**kw:[(None,None,None,None,('127.0.0.1',443))])
    with pytest.raises(ValueError):oa.safe_url('https://example.org/p.pdf')

def test_unpaywall_requires_matching_doi_and_explicit_licence(monkeypatch):
    monkeypatch.setattr(oa,'get_json',lambda url:{'doi':'10.1234/wrong','is_oa':True,'oa_locations':[{'url_for_pdf':'https://publisher.org/p.pdf','license':'cc-by'}]})
    assert oa.unpaywall_locations({'doi':'10.1234/right'})==[]

def test_missing_ids_require_unambiguous_title_year_author_match(monkeypatch):
    record={'id':'C1234','title':'Swallowing impairment after cerebral stroke','year':2024,'authors':['Smith, Jane']}
    hit={'title':record['title'],'pubYear':'2024','authorString':'Smith J, Doe K','source':'MED','id':'123456','doi':'10.1234/test'}
    monkeypatch.setattr(oa,'get_json',lambda url:{'resultList':{'result':[hit]}})
    found=oa.identify(record)
    assert found['pmid']=='123456' and found['identifier_match']['provider']=='Europe PMC'
    assert 'pmid' not in record
    monkeypatch.setattr(oa,'get_json',lambda url:{'resultList':{'result':[hit,dict(hit,id='456789')]}})
    assert oa.identify(record)==record
    monkeypatch.setattr(oa,'get_json',lambda url:{'resultList':{'result':[dict(hit,authorString='Smithson J')]}})
    assert oa.identify(record)==record
    monkeypatch.setattr(oa,'get_json',lambda url:{'doi':'10.1234/right','is_oa':True,'oa_locations':[{'url_for_pdf':'https://publisher.org/p.pdf','license':None}]})
    assert oa.unpaywall_locations({'doi':'10.1234/right'})==[]


def test_practice_candidates_use_their_own_ready_import():
    class ImportStore:
        def get(self,key,default=None):
            return {'open-access/decisions-ready.json':{'at':'ready'},
                    'screening/records.json':{'chunks':['records-000.json']},
                    'screening/records-000.json':[{'id':'PLE-0123456789abcdef','title':'Practice paper'}]}.get(key,default)
    rows=oa.candidates('practice',ImportStore())
    assert rows[0]['id']=='PLE-0123456789abcdef' and oa.ID.fullmatch(rows[0]['id'])
    assert oa.BUCKETS['practice'] not in [oa.BUCKETS['aphasia'],oa.BUCKETS['dysphagia']]


def test_collections_start_together_and_one_failure_does_not_stop_the_others(monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    barrier=threading.Barrier(3);finished=[]
    def fake_run(chapter,max_records,deadline):
        barrier.wait(timeout=3)
        if chapter=='dysphagia':raise RuntimeError('One provider failed')
        finished.append(chapter)
    monkeypatch.setattr(oa,'ProcessPoolExecutor',ThreadPoolExecutor)
    monkeypatch.setattr(oa,'run',fake_run)
    assert oa.run_collections(list(oa.BUCKETS),20,999999999) is True
    assert set(finished)=={'aphasia','practice'}


def test_interrupted_collection_saves_records_before_the_ten_record_checkpoint(monkeypatch):
    store=MemoryStore();rows=[{'id':'C'+str(n)} for n in range(5)];calls=[]
    def collect(store,row,old):
        if len(calls)==2:raise KeyboardInterrupt
        calls.append(row['id'])
        return {'id':row['id'],'checked_at':oa.now(),'status':'not_found'}
    monkeypatch.setattr(oa,'R2',lambda bucket:store)
    monkeypatch.setattr(oa,'candidates',lambda *args:rows)
    monkeypatch.setattr(oa,'collect_one',collect)
    with pytest.raises(KeyboardInterrupt):oa.run('practice',20,oa.time.monotonic()+60)
    assert set(store.files[oa.PREFIX+'index.json'])=={'C0','C1'}
    assert store.files[oa.PREFIX+'summary.json']['processed_this_run']==2
    assert store.files[oa.PREFIX+'summary.json']['running'] is False


class MemoryStore:
    conditional_writes=True
    def __init__(self,files=None):
        self.files=copy.deepcopy(files or {})
        self.versions={key:1 for key in self.files}
        self.before_put=None
    def get(self,key,default=None): return copy.deepcopy(self.files.get(key,default))
    def get_with_etag(self,key,default=None):
        return self.get(key,default),self.versions.get(key)
    def put(self,key,value):
        self.files[key]=copy.deepcopy(value)
        self.versions[key]=self.versions.get(key,0)+1
    def put_if_match(self,key,value,etag):
        if self.before_put: self.before_put(key)
        if self.versions.get(key)!=etag: raise oa.PreconditionFailed(key)
        self.put(key,value)
    def delete(self,key):
        self.files.pop(key,None);self.versions.pop(key,None)
    def delete_if_match(self,key,etag):
        if self.versions.get(key)!=etag: raise oa.PreconditionFailed(key)
        self.delete(key)
    def decision(self,item): return self.get(item['key'])
    blocked=oa.R2.blocked
    def exists(self,key): return key in self.files
    def entries(self,prefix): return [{'key':k,'etag':self.versions[k]} for k in self.keys(prefix)]
    def keys(self,prefix): return [k for k in self.files if k.startswith(prefix)]
    def call(self,method,key,data=None,**kwargs):
        if method=='GET': return self.get(key)
        assert method=='PUT'
        self.put(key,data)
    def verify_conditions(self): return self.conditional_writes


CHAPTER_IDS={'aphasia':'C101','dysphagia':'DYS-0123456789abcdef','practice':'PLE-0123456789abcdef'}
INDEX=oa.PREFIX+'index.json'
SUMMARY=oa.PREFIX+'summary.json'
READY=oa.PREFIX+'decisions-ready.json'

def aphasia_register(root,base,monthly):
    folder=root/'screening';folder.mkdir()
    (folder/'candidates.yaml').write_text(oa.yaml.safe_dump({'candidates':base}))
    (folder/'monthly-candidates.json').write_text(json.dumps(monthly))

def test_monthly_aphasia_register_and_latest_primary_receipts(tmp_path,monkeypatch):
    monkeypatch.setattr(oa,'ROOT',tmp_path)
    aphasia_register(tmp_path,[{'id':'C1','title':'base'},{'id':'C3','duplicate_of':'C1'}],
                     [{'id':'C1','title':'overlay'},{'id':'C2','title':'monthly'}])
    inbox=tmp_path/'logs/portal/inbox';inbox.mkdir(parents=True)
    for name,stamp,decision,role in [('z',1,'exclude',''),('a',2,'include',''),('b',3,'exclude','check')]:
        event=dict(id='C2',stage='title_abstract',decision=decision,role=role,submitted=f'2026-12-01T00:00:0{stamp}Z')
        (inbox/f'{name}_screen_test.json').write_text(json.dumps(event))
    rows={r['id']:r for r in oa.candidates('aphasia',None)}
    assert rows['C1']['title']=='base' and rows['C2']['kept'] and not rows['C2']['excluded']
    assert rows['C3']['excluded']

@pytest.mark.parametrize('chapter',['dysphagia','practice'])
def test_monthly_remote_merge_preserves_base_and_detects_collision(chapter):
    id=CHAPTER_IDS[chapter]
    base=dict(id=id,doi='10.1234/one',title='Base title')
    monthly=dict(base,id=id[:-1]+'0',doi='10.1234/two')
    store=MemoryStore({READY:{'at':'now','version':2},'screening/records.json':{'chunks':['base']},
                       'screening/base':[base],'monthly/records.json':[dict(base,title='Formatting change'),monthly]})
    assert oa.candidates(chapter,store)==[base,monthly]
    store.put('monthly/records.json',[dict(base,doi='10.1234/different')])
    collision,=oa.candidates(chapter,store)
    assert collision['reconciliation_error']==f'Conflicting papers for {id}'

def test_validates_whole_worklist_before_r2_and_writes_empty_summary(tmp_path,monkeypatch):
    path=tmp_path/'in.json';out=tmp_path/'out.json'
    row=dict(id='C1',chapter='aphasia')
    monkeypatch.setattr(oa,'R2',lambda *args:pytest.fail('Opened R2'))
    monkeypatch.setattr(sys,'argv',['collect','--candidates-file',str(path),'--summary-out',str(out)])
    path.write_text('[]');oa.main()
    summary=json.loads(out.read_text())
    assert summary['records']=={} and set(summary['chapters'])==set(CHAPTER_IDS)
    assert all(not any(v.values()) for v in summary['chapters'].values())
    path.write_text(json.dumps([row,row]));assert oa.worklist(path,'aphasia')==[row]
    for invalid in [dict(row,id='C1\n'),dict(row,chapter='practice'),dict(row,title='conflict'),dict(row,id='U'+'a'*32)]:
        path.write_text(json.dumps([row,invalid]))
        with pytest.raises(SystemExit):oa.main()
        assert json.loads(out.read_text())==summary
    path.write_text(json.dumps([row]))
    with pytest.raises(ValueError):oa.worklist(path,'practice')

@pytest.mark.parametrize('chapter',CHAPTER_IDS)
def test_targeted_cooldown_cached_excluded_and_unrelated_backlog(chapter,tmp_path,monkeypatch):
    id=CHAPTER_IDS[chapter]
    prefix='C' if chapter=='aphasia' else id.split('-')[0]+'-'
    def record(n):return dict(chapter=chapter,id=prefix+(str(n) if chapter=='aphasia' else f'{n:016x}'),title=f'Paper {n}')
    rows=[record(n) for n in range(1,5)]
    first,cached,blocked,untouched=[r['id'] for r in rows]
    source=dict(provider='Europe PMC',licence='cc-by',version='publishedVersion')
    receipt=dict(status='available',source=source)
    index={first:dict(status='not_found',checked_at=oa.now()),cached:receipt,untouched:receipt}
    store=MemoryStore({INDEX:index,READY:{'version':2,'at':'now'},SUMMARY:{'running':True,'candidates':50000},
                       f'open-access/status/{blocked}.json':receipt,f'open-access/pdf/{cached}.pdf':b'cached',
                       f'open-access/pdf/{blocked}.pdf':b'excluded',f'open-access/decisions/{blocked}/primary.json':{'decision':'exclude'}})
    monkeypatch.setattr(oa,'R2',lambda bucket:store)
    monkeypatch.setattr(oa,'ROOT',tmp_path)
    aphasia_register(tmp_path,[],rows)
    attempts=[]
    def retrieve(row):
        attempts.append(row['id']);return None,None,[]
    monkeypatch.setattr(oa,'retrieve',retrieve)
    out=tmp_path/'out.json'
    assert not oa.run_targeted(rows[:3],out,10,oa.time.monotonic()+60)
    report=json.loads(out.read_text())
    assert attempts==[first]
    assert report['chapters'][chapter]==dict(attempted=1,not_found=1,available=1,retry=0,excluded=1)
    assert report['records'][cached]==dict(chapter=chapter,status='available',**source)
    assert report['records'][blocked]['provider']=='Europe PMC'
    assert not store.exists(f'open-access/pdf/{blocked}.pdf')
    assert store.get(INDEX)[untouched]==receipt
    assert store.get(SUMMARY)=={'running':True,'candidates':50000}

@pytest.mark.parametrize('chapter,ready',[('dysphagia',{'at':'legacy'}),('practice',None)])
def test_targeted_readiness_preserves_all_objects(chapter,ready,tmp_path,monkeypatch):
    row=dict(id=CHAPTER_IDS[chapter],chapter=chapter)
    files={INDEX:{row['id']:{'status':'available'}},READY:ready}
    store=MemoryStore(files);monkeypatch.setattr(oa,'R2',lambda bucket:store)
    out=tmp_path/'summary'
    assert oa.run_targeted([row],out,100,oa.time.monotonic()+60)
    counts=json.loads(out.read_text())['chapters'][chapter]
    assert counts['attempted']==0 and counts['retry']==1 and store.files==files

@pytest.mark.parametrize('limit,delta,attempted',[(0,60,0),(5,-1,0),(1,60,1)])
def test_target_deadline_and_global_cap_report_unstarted_ids(limit,delta,attempted,tmp_path,monkeypatch):
    rows=[dict(chapter=c,id=CHAPTER_IDS[c]) for c in ('dysphagia','practice')]
    stores={b:MemoryStore({READY:dict(version=2,at='now')}) for b in oa.BUCKETS.values()}
    monkeypatch.setattr(oa,'R2',stores.__getitem__);monkeypatch.setattr(oa,'retrieve',lambda r:(None,None,[]))
    out=tmp_path/'summary'
    assert oa.run_targeted(rows,out,limit,oa.time.monotonic()+delta)
    report=json.loads(out.read_text())
    assert sum(c['attempted'] for c in report['chapters'].values())==attempted
    assert sum(c['retry'] for c in report['chapters'].values())==2-attempted

def test_index_conflict_merges_only_dirty_ids_and_preserves_deletions(monkeypatch):
    old=dict(id='C1',status='retry')
    store=MemoryStore({INDEX:{'C1':old,'C2':old,'C3':old}})
    def concurrent(key):
        if key!=INDEX:return
        store.before_put=None
        store.put(INDEX,{'C9':dict(status='retry'),'C3':dict(status='available',source={'licence':'cc0'})})
        store.put('open-access/pdf/C3.pdf',b'concurrent')
        store.put('open-access/decisions/C4/a',dict(decision='exclude'))
    store.before_put=concurrent
    dirty={'C1':(old,dict(old,status='not_found')),'C3':(old,dict(old,status='not_found')),
           'C4':(None,dict(id='C4',status='not_found'))}
    result=oa.commit_index(store,dirty)
    assert set(result)=={'C3','C4','C9'} and result['C3']['status']=='available'
    assert result['C4']['status']=='excluded' and not dirty

def test_summary_conflict_cannot_replace_newer_finished_pass():
    store=MemoryStore({INDEX:{'C1':{'status':'available'}}})
    def newer(key):
        assert key==SUMMARY
        store.before_put=None
        store.put(INDEX,{'C2':{'status':'excluded'}})
        oa.publish_summary(store,dict(running=False),11)
    store.before_put=newer
    oa.publish_summary(store,dict(running=True),10)
    assert store.get(SUMMARY)==dict(revision=11,running=False,counts={'excluded':1})

def test_retry_cleanup_preserves_newer_marker():
    key='open-access/retry/C1.json'
    store=MemoryStore({key:{'at':'old'}})
    _,etag=store.get_with_etag(key)
    store.put(key,{'at':'new'})
    oa.clear_retry(store,'C1',etag)
    assert store.get(key)=={'at':'new'}
    oa.clear_retry(store,'C1',store.versions[key])
    assert not store.exists(key)

def test_normal_priority_orders_by_retry_kept_then_newest_discoveries():
    rows=[dict(id='C1'),dict(id='C2',discovered_at='2026-11-01'),dict(id='C3',discovered_at='2026-12-01'),
          dict(id='C4',kept=True),dict(id='C5')]
    assert [r['id'] for r in sorted(rows,key=lambda r:oa.priority(r,{'C5'}))]==['C5','C4','C3','C2','C1']


def test_europe_pmc_crosschecks_ids_oa_flags_and_article_level_jats(monkeypatch):
    record={'doi':'10.1234/test','pmid':'5678'}
    row=dict(pmcid='PMC3525259',pmid='5678',doi=record['doi'],isOpenAccess='Y',hasPDF='Y')
    def lookup(url):
        query=oa.U.parse_qs(oa.U.urlsplit(url).query)
        assert query['resultType']==['core'] and query['query']==['EXT_ID:5678 AND SRC:MED']
        return {'resultList':{'result':[row]}}
    monkeypatch.setattr(oa,'get_json',lookup)
    xml=b'<article><front><article-meta/></front><back><permissions><license>cc-by</license></permissions></back></article>'
    monkeypatch.setattr(oa,'public_get',lambda url:(xml,url))
    assert oa.europe_pmc_locations(record)==[]
    xml=b'<article><front><article-meta><permissions><license xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="https://creativecommons.org/licenses/by/4.0/"/></permissions></article-meta></front></article>'
    found,=oa.europe_pmc_locations(record)
    assert found['licence']=='cc-by' and found['url'].endswith('PMCxxxx353/PMC3525259.zip')
    for field,value in [('doi','10.1000/wrong'),('pmid','987'),('isOpenAccess','N'),('hasPDF','N'),('pmcid','invalid')]:
        old=row[field];row[field]=value
        assert not oa.europe_pmc_locations(record)
        row[field]=old

def test_archive_reads_only_exact_member_and_enforces_both_byte_limits(monkeypatch):
    def archive(members):
        out=io.BytesIO()
        with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_DEFLATED) as z:
            for name,content in members:z.writestr(name,content)
        return out.getvalue()
    monkeypatch.setattr(oa,'MAX_PDF',400)
    name='PMC123.pdf'
    data=archive([('other.pdf',b'a'*3000),(name,b'expected')])
    assert oa.archive_pdf(data,'PMC123')==b'expected'
    with pytest.raises(ValueError):oa.archive_pdf(archive([('../'+name,b'a')]),'PMC123')
    with pytest.raises(ValueError):oa.archive_pdf(archive([(name,b'a'*401)]),'PMC123')
    with pytest.raises(ValueError):oa.archive_pdf(data+b' '*400,'PMC123')

def test_openalex_locations_check_supplied_ids_licence_and_location_oa(monkeypatch):
    loc=dict(pdf_url='https://publisher.test/oa',license='cc-by',is_oa=True,version='acceptedVersion')
    data=dict(ids={'pmid':'https://pubmed.ncbi.nlm.nih.gov/123'},doi='https://doi.org/10.1234/test',
              open_access={'is_oa':True},best_oa_location=loc,
              locations=[dict(loc),dict(loc,pdf_url='http://x'),dict(loc,license=None),dict(loc,is_oa=False)])
    urls=[];monkeypatch.setattr(oa,'get_json',lambda url:urls.append(url) or data)
    record={'pmid':'123','doi':'10.1234/test'}
    found,=oa.openalex_locations(record)
    assert '/works/doi:10.1234/test' in urls[-1] and found['licence_text']=='cc-by' and found['version']=='acceptedVersion'
    assert oa.openalex_locations({'pmid':'123'}) and '/works/pmid:123' in urls[-1]
    assert not oa.openalex_locations(dict(record,pmid='999'))
    assert not oa.openalex_locations(dict(record,doi='10.1234/wrong'))
    data['open_access']['is_oa']=False
    assert not oa.openalex_locations(record)

@pytest.mark.parametrize('provider',['Crossref','OpenAlex'])
def test_compound_family_exact_title_lookup_with_ambiguous_and_truncated_results(provider,monkeypatch):
    record={'authors':['de la Cruz, Ana'],'title':'An exact article title with enough words','year':2024}
    url_part='crossref.org' if provider=='Crossref' else 'openalex.org'
    if provider=='Crossref':
        hit={'type':'journal-article','title':[record['title']],'published':{'date-parts':[[2024]]},'author':[{'family':'de la Cruz'}],'DOI':'10.1234/test'}
        response=lambda rows,count:{'message':{'items':rows,'total-results':count}}
    else:
        hit={'title':record['title'],'publication_year':2024,'authorships':[{'author':{'display_name':'Ana de la Cruz'}}],
             'ids':{'doi':'https://doi.org/10.1234/test'}}
        response=lambda rows,count:{'results':rows,'meta':{'count':count}}
    for rows,total,expected in [([hit],1,True),([hit,hit],2,False),([hit],2,provider=='Crossref')]:
        monkeypatch.setattr(oa,'get_json',lambda url:response(rows,total) if url_part in url else {})
        found=oa.identify(record)
        if expected: assert found['doi']=='10.1234/test' and found['identifier_match']['provider']==provider
        else: assert found==record

@pytest.mark.parametrize('code,retry',[(404,False),(429,True),(503,True)])
def test_http_miss_and_transient_resolver_failures(code,retry,monkeypatch):
    def fail(url):raise oa.urllib.error.HTTPError(url,code,'provider',{},None)
    monkeypatch.setattr(oa,'get_json',fail)
    content,source,errors=oa.retrieve({'pmid':'123'})
    assert (content,source)==(None,None) and bool(errors)==retry

def test_r2_wire_conditions_and_precondition_failure(monkeypatch):
    monkeypatch.setenv('CLOUDFLARE_ACCOUNT_ID','account')
    monkeypatch.setenv('CLOUDFLARE_API_TOKEN','test')
    monkeypatch.delenv('STROKE_KB_WRANGLER',raising=False)
    store=oa.R2('test');store.conditional_delete=True;headers=[]
    class Response(io.BytesIO):
        def __init__(self):super().__init__(b'{}');self.headers={'ETag':'"abc"'}
    def send(req,timeout):
        headers.append({k.lower():v for k,v in req.header_items()})
        if len(headers)==4:raise oa.urllib.error.HTTPError(req.full_url,412,'changed',{},None)
        return Response()
    monkeypatch.setattr(oa.H,'urlopen',send)
    assert store.get_with_etag(INDEX)==({},'"abc"')
    store.put_if_match(INDEX,{},'"abc"');store.put_if_match(INDEX,{},None)
    with pytest.raises(oa.PreconditionFailed):store.delete_if_match(INDEX,'abc')
    assert headers[1]['if-match']=='"abc"' and headers[2]['if-none-match']=='*' and headers[3]['if-match']=='"abc"'


def test_normal_cleanup_removes_orphans_and_reappearing_excluded_pdfs(monkeypatch):
    source={'provider':'PMC','sha256':'digest'}
    store=MemoryStore({INDEX:{'C2':dict(id='C2',status='excluded',source=source)},
                       'open-access/status/C1.json':dict(id='C1',status='available',source=source),
                       'open-access/decisions/C3/a':{'decision':'exclude'}})
    for id in ('C1','C2','C3'):store.put(f'open-access/pdf/{id}.pdf',b'orphan')
    monkeypatch.setattr(oa,'R2',lambda b:store)
    monkeypatch.setattr(oa,'candidates',lambda *args:[dict(id='C1',excluded=True),dict(id='C2',excluded=True)])
    oa.run('aphasia',0,0)
    for id in ('C1','C2','C3'):
        assert not store.exists(f'open-access/pdf/{id}.pdf')
        assert store.get(INDEX)[id]['status']==store.get(f'open-access/status/{id}.json')['status']=='excluded'
    assert store.get(INDEX)['C1']['source']==store.get(INDEX)['C2']['source']==source

def test_rest_only_does_not_probe_or_assume_conditions(monkeypatch):
    monkeypatch.setenv('CLOUDFLARE_ACCOUNT_ID','test')
    monkeypatch.delenv('R2_ACCESS_KEY_ID',raising=False)
    store=oa.R2('test')
    monkeypatch.setattr(store,'call',lambda *a,**kw:pytest.fail('Unexpected REST probe'))
    assert store.verify_conditions() is False

def test_unpaywall_does_not_bridge_a_conflicting_pmid(monkeypatch):
    article=dict(doi='10.1234/test',is_oa=True,oa_locations=[dict(url_for_pdf='https://publisher.test/p.pdf',license='cc-by')])
    row=dict(doi='10.1234/other',pmid='123')
    monkeypatch.setattr(oa,'get_json',lambda url:article if 'unpaywall' in url else {'resultList':{'result':[row]}})
    assert not oa.unpaywall_locations({'doi':article['doi'],'pmid':'123'})
    row['doi']=article['doi']
    assert oa.unpaywall_locations({'doi':article['doi'],'pmid':'123'})

def test_late_index_commit_refreshes_counts_without_restoring_old_running_state():
    store=MemoryStore({INDEX:{'C1':{'status':'available'}}})
    oa.publish_summary(store,{'running':False},20)
    store.put(INDEX,{'C1':{'status':'available'},'C2':{'status':'excluded'}})
    newer=oa.publish_summary(store,{'running':True},19)
    assert newer['revision']>20 and not newer['running']
    assert newer['counts']=={'available':1,'excluded':1}


def test_s3_adapter_preserves_etags_and_creation_conditions(monkeypatch):
    from types import SimpleNamespace
    class ClientError(Exception):
        def __init__(self,code):self.response={'ResponseMetadata':{'HTTPStatusCode':code}}
    monkeypatch.setitem(sys.modules,'botocore.exceptions',SimpleNamespace(ClientError=ClientError))
    calls=[]
    class Client:
        def get_object(self,**kwargs):
            if kwargs['Key']=='missing': raise ClientError(404)
            return {'Body':io.BytesIO(b'{"works":true}'),'ETag':'"abc"'}
        def put_object(self,**kwargs):
            calls.append(kwargs)
            if kwargs.get('IfMatch')=='"stale"':raise ClientError(412)
    monkeypatch.setenv('CLOUDFLARE_ACCOUNT_ID','account')
    store=oa.R2('test');store.s3=Client()
    assert store.get_with_etag('missing',{})==({},None)
    assert store.get_with_etag(INDEX)==({'works':True},'"abc"')
    store.put_if_match(INDEX,{},None)
    assert calls[-1]['IfNoneMatch']=='*' and calls[-1]['Bucket']=='test'
    with pytest.raises(oa.PreconditionFailed):store.put_if_match(INDEX,{},'stale')

def test_stale_inbox_include_does_not_override_newer_registered_exclusion(tmp_path,monkeypatch):
    monkeypatch.setattr(oa,'ROOT',tmp_path)
    aphasia_register(tmp_path,[dict(id='C1',screening=[dict(stage='full_text',decision='exclude',date='2026-12-03')])],[])
    inbox=tmp_path/'logs/portal/inbox';inbox.mkdir(parents=True)
    (inbox/'old_screen_include.json').write_text(json.dumps(dict(id='C1',stage='full_text',decision='include',submitted='2026-12-01T00:00:00Z')))
    row,=oa.candidates('aphasia',None)
    assert row['excluded'] and not row['kept']

def test_concurrent_per_id_exclusion_deletes_late_bytes_even_if_index_lags():
    old=dict(id='C1',status='not_found')
    excluded=dict(old,status='excluded',source={'sha256':'previous'})
    store=MemoryStore({INDEX:{'C1':old},'open-access/status/C1.json':excluded,'open-access/pdf/C1.pdf':b'late'})
    result=oa.commit_index(store,{'C1':(old,dict(old,status='available'))})
    assert result['C1']==excluded and not store.exists('open-access/pdf/C1.pdf')


def test_monthly_rest_only_writes_records_then_full_run_folds_receipts(tmp_path,monkeypatch,capsys):
    rows=[dict(id=f'C{n}',chapter='aphasia',title=f'Paper {n}') for n in range(1,14)]
    aphasia_register(tmp_path,[],rows)
    monkeypatch.setattr(oa,'ROOT',tmp_path)
    source={'provider':'PMC','licence':'cc-by','sha256':oa.hashlib.sha256(b'PDF').hexdigest()}
    cached=dict(id='C1',status='available',source=source,checked_at=oa.now())
    files={INDEX:{'C1':dict(status='not_found'),'C3':dict(cached,id='C3')},
           SUMMARY:{'running':True},'open-access/status/C1.json':cached,
           'open-access/pdf/C1.pdf':b'PDF','open-access/pdf/C3.pdf':b'PDF',
           'open-access/decisions/C13/a':dict(decision='exclude'),
           'open-access/pdf/C13.pdf':b'blocked','open-access/retry/C1.json':{'at':'saved'}}
    class RestStore(MemoryStore):
        conditional_writes=False
        def get_with_etag(self,*args):pytest.fail('REST ETag read')
        def put_if_match(self,*args):pytest.fail('REST conditional write')
        def delete_if_match(self,*args):pytest.fail('REST conditional delete')
    store=RestStore(files)
    monkeypatch.setattr(oa,'R2',lambda _:store)
    downloaded=[]
    def retrieve(row):
        downloaded.append(row['id'])
        return b'PDF',source,[]
    monkeypatch.setattr(oa,'retrieve',retrieve)
    out=tmp_path/'pdf-summary.json'
    target=[row for row in rows if row['id']!='C3']
    assert not oa.run_targeted(target,out,20,oa.time.monotonic()+60)
    assert sorted(downloaded)==sorted(f'C{n}' for n in [2,*range(4,13)])
    assert json.loads(out.read_text())['chapters']['aphasia']==dict(
        attempted=10,available=11,not_found=0,retry=0,excluded=1)
    assert store.get(INDEX)==files[INDEX] and store.get(SUMMARY)==files[SUMMARY]
    assert store.versions[INDEX]==store.versions[SUMMARY]==1
    changed={key for key,version in store.versions.items() if version!=1 or key not in files}
    assert all(oa.re.fullmatch(r'open-access/(?:pdf/C\d+\.pdf|status/C\d+\.json|history/C\d+/[^/]+\.json)',k) for k in changed)
    assert len(store.keys('open-access/history/'))==10
    assert not store.exists('open-access/pdf/C13.pdf')
    monkeypatch.setattr(oa,'retrieve',lambda row:pytest.fail('Unexpected refetch'))
    oa.run('aphasia',20,oa.time.monotonic()+60)
    assert store.get(INDEX)['C1']==dict(cached,handled_retry='1')
    assert store.get(INDEX)['C2']==store.get('open-access/status/C2.json')
    assert store.get('open-access/status/C3.json')==files[INDEX]['C3']
    assert store.get(SUMMARY)['counts']==dict(available=12,excluded=1)
    assert 'single-writer' in capsys.readouterr().out

@pytest.mark.parametrize('kwargs,compatible',[
    ({'year':2022},True),({'year':2021},False),
    ({'first_author':'Sørensen'},True),({'first_author':'Other'},False),
])
def test_sparse_title_match_still_checks_supplied_fields(kwargs,compatible):
    base=dict(title='Aphasia after stroke',year=2022,first_author='Sorensen')
    assert oa.same_paper(base,dict(title='Aphasia after stroke.',**kwargs))==compatible

def test_non_latin_title_and_discovery_provenance_reconciliation():
    assert oa.same_paper({'title':'  脳卒中   失語症'}, {'title':'脳卒中 失語症'})
    assert not oa.same_paper({'title':'脳卒中'}, {'title':'失語症'})
    assert not oa.same_paper({'title':'दिन'}, {'title':'दीन'})
    a={'title':'A', 'sources':[dict(search='S2',file='export',record=12)]}
    b={'title':'B', 'sources':[dict(search='S2',file='export',record='12')]}
    assert oa.same_paper(a,b)
    assert not oa.same_paper(dict(a,doi='10.1/one'),dict(b,doi='10.1/two'))
    b['sources'][0]['record']=13
    assert not oa.same_paper(a,b)
    del b['sources'][0]['record']
    assert not oa.same_paper(a,b)
    del a['sources'][0]['record']
    assert oa.same_paper(a,b)
    del b['sources'][0]['file']
    assert not oa.same_paper(a,b)

@pytest.mark.parametrize('conditional',[True,False])
def test_monthly_cli_reports_record_conflicts_and_lookup_retries_but_completes(conditional,tmp_path,monkeypatch,capsys):
    base=[dict(id='C1',doi='10.123/wrong'),dict(id='C2',title='失語症'),dict(id='C3',title='Title only')]
    aphasia_register(tmp_path,base,[])
    rows=[dict(row,chapter='aphasia') for row in base]
    rows[0]['doi']='10.123/other'
    rows.append(dict(chapter='aphasia',id='C4',pmid='111'))
    store=MemoryStore({'open-access/status/C4.json':dict(id='C4',pmid='222',status='not_found')})
    store.conditional_writes=conditional
    monkeypatch.setattr(oa,'ROOT',tmp_path)
    monkeypatch.setattr(oa,'R2',lambda _:store)
    seen=[]
    def retrieve(row):
        seen.append(row['id'])
        return None,None,['temporary error'] if row['id']=='C2' else []
    monkeypatch.setattr(oa,'retrieve',retrieve)
    path=tmp_path/'input.json';path.write_text(json.dumps(rows))
    out=tmp_path/'pdf-summary.json'
    monkeypatch.setattr(sys,'argv',['collect','--candidates-file',str(path),'--summary-out',str(out)])
    oa.main()
    assert seen==['C2','C3']
    assert json.loads(out.read_text())['chapters']['aphasia']==dict(attempted=2,available=0,excluded=0,not_found=1,retry=3)
    log=capsys.readouterr().out
    assert 'Conflicting papers for C1' in log and 'Conflicting collected identifiers for C4' in log
    assert store.get('open-access/status/C4.json')['pmid']=='222'
    assert store.get('open-access/status/C4.json')['status']=='retry'

@pytest.mark.parametrize('markup,expected',[
    ('<license_ref>cc-by</license_ref>','cc-by'),
    ('<ali:license_ref>cc0</ali:license_ref>','cc0'),
    ('<ext-link xlink:href="https://creativecommons.org/licenses/by/4.0/"/>',None),
    ('<uri>cc-by</uri>',None),('<ref:license_ref xmlns:ref="urn:unrelated">cc-by</ref:license_ref>',None),('<p><license_ref>cc-by</license_ref></p>',None),('cc-by',None),
])
def test_jats_accepts_only_article_licence_attributes_or_direct_references(markup,expected,monkeypatch):
    xml=f'<article xmlns:ali="http://www.niso.org/schemas/ali/1.0/" xmlns:xlink="http://www.w3.org/1999/xlink"><front><article-meta><permissions><license>{markup}</license></permissions></article-meta></front></article>'
    monkeypatch.setattr(oa,'public_get',lambda url:(xml.encode(),url))
    assert oa.jats_licence('PMC123',{})==expected

@pytest.mark.parametrize('code',[401,403])
def test_denied_pdf_is_a_location_miss(code,monkeypatch):
    for name in ('pmc_locations','europe_pmc_locations','openalex_locations'):
        monkeypatch.setattr(oa,name,lambda r:[])
    monkeypatch.setattr(oa,'unpaywall_locations',lambda r:[dict(url='https://publisher/p',provider='Unpaywall')])
    def denied(url,limit):raise oa.urllib.error.HTTPError(url,code,'denied',{},None)
    monkeypatch.setattr(oa,'public_get',denied)
    assert oa.retrieve({'pmid':'123'})==(None,None,[])

@pytest.mark.parametrize('code',[401,403,429])
def test_openalex_without_key_skips_denied_metadata_and_identification(code,monkeypatch):
    monkeypatch.delenv('OPENALEX_API_KEY',raising=False)
    def responses(url):
        if 'api.openalex.org' in url:raise oa.urllib.error.HTTPError(url,code,'denied',{},None)
        return {}
    monkeypatch.setattr(oa,'get_json',responses)
    unidentified=dict(title='Exact title of a sufficiently long study',year=2022,first_author='Smith')
    assert oa.retrieve({'doi':'10.1234/one'})==(None,None,[])
    assert oa.identify(unidentified)==unidentified
    monkeypatch.setenv('OPENALEX_API_KEY','test')
    assert oa.retrieve({'doi':'10.1234/one'})[2]
    with pytest.raises(oa.urllib.error.HTTPError):oa.identify(unidentified)

def test_identifier_lookup_filters_epmc_source_conference_and_crossref_type(monkeypatch):
    record=dict(title='An exact title of a research study',year=2022,first_author='Sørensen')
    assert oa.normal_text('ØŁßĐ')=='olssd'
    med=dict(title=record['title'],id='123',source='MED',pubYear='2022',authorString='Sorensen A',doi='10.1234/wrong')
    epmc=[dict(med,source='PPR'),dict(med,pubTypeList={'pubType':['Conference Abstract']})]
    hit={'type':'journal-article','title':[record['title']],'author':[{'family':'Sorensen'}],
         'issued':{'date-parts':[[2022]]},'DOI':'10.1234/right'}
    results=[dict(hit,type='proceedings-article'),dict(hit,author=[{'family':'Other'}]),hit]
    def data(url):
        if 'crossref.org' in url:return {'message':{'total-results':900,'items':results}}
        if 'ebi.ac.uk' in url:return {'resultList':{'result':epmc}}
        return {}
    monkeypatch.setattr(oa,'get_json',data)
    assert oa.identify(record)['doi']==hit['DOI']
    results.append(dict(hit,DOI='10.1234/ambiguous'))
    assert oa.identify(record)==record
    results.clear()
    assert oa.identify(record)==record

def test_mupdf_parser_errors_are_location_misses(monkeypatch):
    import pymupdf
    def corrupt(**kw):raise RuntimeError('corrupt page tree')
    monkeypatch.setattr(pymupdf,'open',corrupt)
    with pytest.raises(ValueError,match='Unreadable PDF'):oa.verify_pdf(b'%PDF-'+b'x'*1024)

def test_s3_probe_checks_etag_reads_and_rejects_stale_writes(monkeypatch):
    from types import SimpleNamespace
    for key in ('CLOUDFLARE_ACCOUNT_ID','R2_ACCESS_KEY_ID','R2_SECRET_ACCESS_KEY'):
        monkeypatch.setenv(key,'test')
    monkeypatch.setitem(sys.modules,'boto3',SimpleNamespace(client=lambda *a,**kw:object()))
    store=oa.R2('test');objects=MemoryStore();reads=[]
    def read(key):
        reads.append(key)
        return objects.get_with_etag(key)
    monkeypatch.setattr(store,'put_if_match',objects.put_if_match)
    monkeypatch.setattr(store,'get_with_etag',read)
    monkeypatch.setattr(store,'delete',objects.delete)
    assert store.verify_conditions() and len(reads)==1 and not objects.files
    monkeypatch.setattr(store,'get_with_etag',lambda key:({},None))
    with pytest.raises(RuntimeError,match='read probe'):store.verify_conditions()
    assert not objects.files

    monkeypatch.setattr(store,'get_with_etag',read)
    monkeypatch.setattr(store,'put_if_match',lambda key,value,etag:objects.put(key,value))
    with pytest.raises(RuntimeError,match='ignored a conditional PUT'):store.verify_conditions()
    assert not objects.files

def test_rest_only_legacy_index_blocks_conflicting_identifier_without_receipt(monkeypatch,tmp_path):
    id=CHAPTER_IDS['practice']
    index={id:dict(id=id,doi='10.123/old',status='available')}
    store=MemoryStore({INDEX:index,READY:dict(at='ready'),f'open-access/pdf/{id}.pdf':b'legacy'})
    store.conditional_writes=False
    monkeypatch.setattr(oa,'R2',lambda _:store)
    monkeypatch.setattr(oa,'retrieve',lambda _:pytest.fail('Attempted conflicting download'))
    out=tmp_path/'pdf-summary.json'
    assert not oa.run_targeted([dict(id=id,chapter='practice',doi='10.123/new')],out,10,oa.time.monotonic()+60)
    assert json.loads(out.read_text())['records'][id]['status']=='retry'
    assert store.get(f'open-access/status/{id}.json')['doi']=='10.123/old'
    assert store.get(INDEX)==index and store.versions[INDEX]==1
