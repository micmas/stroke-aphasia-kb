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
    assert json.loads((tmp_path/'one/candidates.json').read_text())==[]
    m.collect(tmp_path/'two',state,fetch(['1','2']),[SPEC])
    assert [x['pmid'] for x in json.loads((tmp_path/'two/candidates.json').read_text())]==['2']
    m.collect(tmp_path/'three',state,fetch(['1','2']),[SPEC])
    assert json.loads((tmp_path/'three/candidates.json').read_text())==[]

def test_incomplete_does_not_advance_state(tmp_path):
    state=tmp_path/'state.json';state.write_text('{}')
    assert m.collect(tmp_path/'out',state,lambda *a,**k:([{'pmid':'1'}],2),[SPEC])==1
    assert json.loads(state.read_text())=={}

def test_changed_query_is_new_baseline(tmp_path):
    state=tmp_path/'state.json'
    m.collect(tmp_path/'one',state,lambda *a,**k:([{'pmid':'1'}],1),[SPEC])
    m.collect(tmp_path/'two',state,lambda *a,**k:([{'pmid':'2'}],1),[dict(SPEC,query='different')])
    assert json.loads((tmp_path/'two/candidates.json').read_text())==[]

def test_missing_abstract_never_excluded():
    assert local.suggest({'abstract':''},'unused')['decision']=='unsure'

def test_query_inventory():
    specs=list(m.queries())
    assert {s['chapter'] for s in specs}=={'aphasia','dysphagia','practice'}
    assert all('${' not in s['query'] for s in specs)
