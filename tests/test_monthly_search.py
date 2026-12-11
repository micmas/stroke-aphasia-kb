import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import monthly_search as m
import monthly_screen_local as local

SPEC={'chapter':'aphasia','strategy':'q1','query':'aphasia','years':[2000,None],'validation':'locked'}
def test_baseline_new_records_and_no_repeat(tmp_path):
    state=tmp_path/'state.json'
    def fetch(ids): return lambda *a,**kw: ([{'pmid':x,'title':'Test'} for x in ids],len(ids))
    m.collect(tmp_path/'one',state,fetch(['1']),[SPEC])
    assert [r['pmid'] for r in json.loads((tmp_path/'one/candidates.json').read_text())]==['1']
    first=json.loads((tmp_path/'one/report.json').read_text())[0]
    assert first['new_unique'] is None and first['reconciliation']
    assert first['staged_unique']==first['reconciliation_unique']==1
    m.collect(tmp_path/'two',state,fetch(['1','2']),[SPEC])
    assert [x['pmid'] for x in json.loads((tmp_path/'two/candidates.json').read_text())]==['2']
    m.collect(tmp_path/'three',state,fetch(['1','2']),[SPEC])
    assert json.loads((tmp_path/'three/candidates.json').read_text())==[]
    last=json.loads((tmp_path/'three/report.json').read_text())[0]
    assert not last['reconciliation'] and last['new_unique']==last['staged_unique']==0

def test_incomplete_does_not_advance_state(tmp_path):
    state=tmp_path/'state.json';state.write_text('{}')
    assert m.collect(tmp_path/'out',state,lambda *a,**k:([{'pmid':'1'}],2),[SPEC])==1
    assert json.loads(state.read_text())=={}

def test_changed_query_is_new_baseline(tmp_path):
    state=tmp_path/'state.json'
    m.collect(tmp_path/'one',state,lambda *a,**k:([{'pmid':'1'}],1),[SPEC])
    m.collect(tmp_path/'two',state,lambda *a,**k:([{'pmid':'1'},{'pmid':'2'}],2),[dict(SPEC,query='different')])
    assert [r['pmid'] for r in json.loads((tmp_path/'two/candidates.json').read_text())]==['1','2']
    report=json.loads((tmp_path/'two/report.json').read_text())[0]
    assert report['status']=='baseline' and report['new_unique'] is None and report['reconciliation_unique']==2

def test_legacy_state_reconciled_once_after_complete_retrieval(tmp_path):
    state=tmp_path/'state.json'
    m.collect(tmp_path/'one',state,lambda *a,**k:([{'pmid':'1'}],1),[SPEC])
    legacy=json.loads(state.read_text())
    del legacy['aphasia:q1']['reconciliation_version']
    state.write_text(json.dumps(legacy))
    assert m.collect(tmp_path/'partial',state,lambda *a,**k:([{'pmid':'1'}],2),[SPEC])==1
    assert json.loads(state.read_text())==legacy
    def fetch(*args,**kwargs):
        return [{'pmid':'1'},{'pmid':'2'}],2
    m.collect(tmp_path/'backfill',state,fetch,[SPEC])
    assert [r['pmid'] for r in json.loads((tmp_path/'backfill/candidates.json').read_text())]==['1','2']
    report=json.loads((tmp_path/'backfill/report.json').read_text())[0]
    assert report['status']=='complete' and report['new_unique']==1
    assert report['reconciliation'] and report['reconciliation_unique']==report['staged_unique']==2
    assert json.loads(state.read_text())['aphasia:q1']['reconciliation_version']==1
    m.collect(tmp_path/'repeat',state,fetch,[SPEC])
    assert json.loads((tmp_path/'repeat/candidates.json').read_text())==[]

def test_missing_abstract_never_excluded():
    assert local.suggest({'abstract':''},'unused')['decision']=='unsure'

def test_query_inventory():
    specs=list(m.queries())
    assert {s['chapter'] for s in specs}=={'aphasia','dysphagia','practice'}
    assert all('${' not in s['query'] for s in specs)

def test_new_candidates_carry_first_author_and_mark_the_open_abstract(tmp_path):
    state=tmp_path/'state.json'
    old={'pmid':'1','title':'Old'}
    new={'pmid':'2','title':'New','authors':['van der Berg A','Smith J'],'abstract':'PubMed abstract'}
    bare={'pmid':'3','title':'No abstract or authors'}
    m.collect(tmp_path/'one',state,lambda *a,**k:([old],1),[SPEC])
    m.collect(tmp_path/'two',state,lambda *a,**k:([old,new,bare],3),[SPEC])
    rows={r['pmid']:r for r in json.loads((tmp_path/'two/candidates.json').read_text())}
    assert rows['2']['first_author']=='van der Berg' and rows['2']['abstract_source']=='pubmed' and rows['2']['authors']==['van der Berg A','Smith J']
    assert rows['3']['first_author']=='' and 'abstract_source' not in rows['3']
    # Subscription databases are reported from the saved-alert registry, not as blocked rows.
    assert [r['database'] for r in json.loads((tmp_path/'two/report.json').read_text())]==['pubmed']

def test_local_worker_settles_empty_runs_and_reads_private_abstracts(tmp_path,monkeypatch):
    import io
    withheld=[{'id':'PLE-a','chapter':'practice','title':'Licensed','abstract':'','abstract_withheld':True},
              {'id':'PLE-b','chapter':'practice','title':'Open','abstract':'PubMed abstract'}]
    calls=[]
    class Done:
        def __init__(self,code=0,out=''):self.returncode,self.stdout,self.stderr=code,out,''
    def run(cmd,**kwargs):
        calls.append(cmd)
        if cmd[:3]==['gh','run','download']:
            if cmd[3]=='1':return Done(1)                      # a daily run with nothing pending uploaded nothing
            folder=Path(cmd[cmd.index('--dir')+1]);(folder/'screening-candidates.json').write_text(json.dumps(withheld));return Done()
        if cmd[:2]==['gh','api']:return Done(0,'0\n')
        if 'r2' in cmd:
            if '/monthly/runs/2/' not in cmd[4]:return Done(1)  # run 3: not signed in yet
            Path(cmd[cmd.index('--file')+1]).write_text(json.dumps([dict(withheld[0],abstract='Licensed abstract',abstract_withheld=False),withheld[1]]));return Done()
        raise AssertionError(cmd)
    listed=[{'databaseId':n,'headBranch':'main'} for n in (3,2,1)]+[{'databaseId':9,'headBranch':'feature'}]
    monkeypatch.setattr(local.subprocess,'run',run)
    monkeypatch.setattr(local.subprocess,'check_output',lambda cmd,**k:(calls.append(cmd),json.dumps(listed))[1])
    monkeypatch.setattr(local.urllib.request,'urlopen',lambda *a,**k:io.BytesIO(b'{"models":[]}'))
    monkeypatch.setattr(local.model_config,'resolve',lambda *a:{'model':'test-model'})
    monkeypatch.setattr(local,'suggest',lambda row,model:{'decision':'unsure','rationale':row.get('abstract') or 'none'})
    local.poll(tmp_path)
    assert '100' in calls[0]                                    # looks far enough back past daily alert runs
    assert (tmp_path/'1/complete').exists() and not (tmp_path/'9').exists()
    two=json.loads((tmp_path/'2/suggestions.json').read_text())
    assert two['PLE-a']['rationale']=='Licensed abstract' and two['PLE-b']['rationale']=='PubMed abstract' and (tmp_path/'2/complete').exists()
    # Run 3: the open record is suggested now; the licensed one waits instead of being guessed without its abstract.
    three=json.loads((tmp_path/'3/suggestions.json').read_text())
    assert list(three)==['PLE-b'] and not (tmp_path/'3/complete').exists()
    before=len(calls);local.poll(tmp_path)
    assert not any(c[:3]==['gh','run','download'] for c in calls[before:])   # settled runs are not downloaded again

def local_setup(tmp_path,monkeypatch,download,private=None,runs=(5,)):
    """The worker with GitHub, Wrangler and the model replaced: download(folder) writes a run's results."""
    import io
    calls=[]
    class Done:
        def __init__(self,code=0,out=''):self.returncode,self.stdout,self.stderr=code,out,''
    def run(cmd,**kwargs):
        calls.append(cmd)
        if cmd[:3]==['gh','run','download']:return Done(0 if download(Path(cmd[cmd.index('--dir')+1])) is not False else 1)
        if cmd[:2]==['gh','api']:return Done(0,'1\n')
        if 'r2' in cmd:
            if private is None:return Done(1)
            Path(cmd[cmd.index('--file')+1]).write_text(json.dumps(private()));return Done()
        raise AssertionError(cmd)
    monkeypatch.setattr(local.subprocess,'run',run)
    monkeypatch.setattr(local.subprocess,'check_output',lambda cmd,**k:json.dumps([{'databaseId':n,'headBranch':'main'} for n in runs]))
    monkeypatch.setattr(local.urllib.request,'urlopen',lambda *a,**k:io.BytesIO(b'{"models":[]}'))
    monkeypatch.setattr(local.model_config,'resolve',lambda *a:{'model':'test-model'})
    monkeypatch.setattr(local,'suggest',lambda row,model:{'decision':'unsure','rationale':row.get('abstract') or 'none'})
    return calls

def test_local_worker_never_settles_a_run_on_missing_or_damaged_candidates(tmp_path,monkeypatch):
    downloads=lambda calls:sum(c[:3]==['gh','run','download'] for c in calls)
    state={'write':lambda folder:(folder/'delivery.json').write_text('{}')}          # a delivery was recorded, but its candidates did not arrive
    calls=local_setup(tmp_path,monkeypatch,lambda folder:state['write'](folder))
    local.poll(tmp_path)
    assert not (tmp_path/'5/complete').exists() and not (tmp_path/'5/suggestions.json').exists()
    for damaged in ('[{"id": "PLE-a", "title": ','{"not": "a list"}','[{"title": "no id"}]','["text"]'):
        state['write']=lambda folder,text=damaged:(folder/'screening-candidates.json').write_text(text)
        local.poll(tmp_path)
        assert not (tmp_path/'5/complete').exists() and not (tmp_path/'5/suggestions.json').exists(),damaged
    assert downloads(calls)==5                                                       # each poll fetched the results again
    # An interrupted download leaves files but no marker: it is not read as the run's results.
    def interrupted(folder):
        (folder/'screening-candidates.json').write_text('[]');return False
    state['write']=interrupted
    local.poll(tmp_path)
    assert not (tmp_path/'5/complete').exists() and not (tmp_path/'5/downloaded').exists()
    # Complete results, read cleanly: suggested and settled; the next poll leaves the run alone.
    state['write']=lambda folder:(folder/'screening-candidates.json').write_text(json.dumps([{'id':'PLE-b','chapter':'practice','title':'Open','abstract':'PubMed abstract'}]))
    local.poll(tmp_path)
    assert json.loads((tmp_path/'5/suggestions.json').read_text())['PLE-b']['rationale']=='PubMed abstract' and (tmp_path/'5/complete').exists()
    before=downloads(calls);local.poll(tmp_path);assert downloads(calls)==before
    # A run whose delivery never happened (no delivery.json, no candidates) holds nothing to screen.
    empty=tmp_path/'empty';local_setup(empty,monkeypatch,lambda folder:(folder/'alerts-report.json').write_text('{}'))
    local.poll(empty)
    assert (empty/'5/complete').read_text().startswith('The run delivered nothing')

def test_withheld_abstract_missing_from_the_private_copy_stays_pending(tmp_path,monkeypatch):
    rows=[{'id':'PLE-a','chapter':'practice','title':'Licensed, in the private copy','abstract':'','abstract_withheld':True},
          {'id':'PLE-c','chapter':'practice','title':'Licensed, absent from the private copy','abstract':'','abstract_withheld':True},
          {'id':'PLE-d','chapter':'practice','title':'Licensed, private copy has no text','abstract':'','abstract_withheld':True},
          {'id':'PLE-b','chapter':'practice','title':'Open','abstract':'PubMed abstract'}]
    payload=[dict(rows[0],abstract='Licensed abstract'),dict(rows[2],abstract='')]
    calls=local_setup(tmp_path,monkeypatch,lambda folder:(folder/'screening-candidates.json').write_text(json.dumps(rows)),private=lambda:payload)
    local.poll(tmp_path)
    suggested=json.loads((tmp_path/'5/suggestions.json').read_text())
    assert {k:v['rationale'] for k,v in suggested.items()}=={'PLE-a':'Licensed abstract','PLE-b':'PubMed abstract'}   # never 'none' for a withheld record
    assert not (tmp_path/'5/complete').exists()
    ready,waiting=local.with_private_abstracts(rows,5,tmp_path/'5')
    assert [r['id'] for r in ready]==['PLE-a','PLE-b'] and waiting==2 and 'abstract_withheld' not in ready[0]
    # Once the private copy is complete, the waiting records are suggested with their abstracts and the run settles.
    payload[:]=[dict(r,abstract='Licensed abstract '+r['id']) for r in rows[:3]]
    local.poll(tmp_path)
    suggested=json.loads((tmp_path/'5/suggestions.json').read_text())
    assert suggested['PLE-c']['rationale']=='Licensed abstract PLE-c' and suggested['PLE-d']['rationale']=='Licensed abstract PLE-d' and (tmp_path/'5/complete').exists()
