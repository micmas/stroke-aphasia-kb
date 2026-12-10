import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import monthly_delivery as m
import screening as S

def row(pmid, **kwargs):
    return dict(id='old',pmid=pmid,title='Title '+pmid,authors=['Author A'],year=2026,sources=[{'strategy':'q1','database':'pubmed'}],**kwargs)

def test_duplicate_existing_decision_and_conflicting_ids_are_preserved():
    old=row('1',doi='10.1/a',screening=[{'decision':'exclude'}])
    results,added=m.merge([old],[row('1',doi='10.1/a'),row('2',doi='10.1/a')],'practice','42','2027-01-01')
    assert results[0]==old
    assert len(added)==1 and added[0]['pmid']=='2'
    assert 'screening' not in added[0]

def test_delivery_retry_counts_only_new_papers_and_keeps_abstracts_private(tmp_path):
    (tmp_path/'screening').mkdir();S.save_candidates([dict(row('1'),id='C0001',screening=[{'decision':'exclude'}])],tmp_path)
    out=tmp_path/'out';out.mkdir()
    incoming=[dict(row(p),chapter=c,abstract='Private abstract') for c in m.BUCKETS for p in ('1','2')]
    m.write(out/'candidates.json',incoming)
    m.write(out/'report.json',[{'chapter':c,'database':'pubmed','strategy':'q1','new_unique':2,'date':'2026-12-31T23:00:00+00:00','status':'complete'} for c in m.BUCKETS])
    stores={b:{'screening/records.json':{'chunks':['records-000.json']},'screening/records-000.json':[row('1')]} for b in m.BUCKETS.values()}
    class Store:
        def __init__(self,b):self.data=stores[b]
        def get(self,k,default=None):return self.data.get(k,default)
        def put(self,k,v):self.data[k]=v
    first=m.deliver(out,'42',tmp_path,Store);again=m.deliver(out,'42',tmp_path,Store)
    assert first==again and first['added']==3 and first['month']=='2027-01'
    assert len(m.read(tmp_path/'explorer/monthly-search.json',{})['runs'])==1
    public=m.read(tmp_path/'screening/monthly-candidates.json',[])
    assert len(public)==1 and 'abstract' not in public[0]
    assert S.load_candidates(tmp_path)[0]['screening']==[{'decision':'exclude'}]
    # Applying a decision to the ordinary register takes precedence over the discovery overlay.
    loaded=S.load_candidates(tmp_path);loaded[1]['screening']=[{'decision':'include'}];S.save_candidates(loaded,tmp_path)
    assert len(S.load_candidates(tmp_path))==2
    assert S.load_candidates(tmp_path)[1]['screening']==[{'decision':'include'}]

def test_monthly_candidate_survives_queue_cap(monkeypatch,tmp_path):
    import publish_portal as P
    import screen as SC
    rows=[dict(id='C1',stage='awaiting_ta'),dict(id='C2',stage='awaiting_ta',pmid='2',discovered_at='2027-01-01')]
    monkeypatch.setattr(SC,'load_abstracts',lambda:{})
    monkeypatch.setattr(P.S,'collect',lambda root:dict(candidates=rows,searches=[],reasons={},stageLabels={}))
    monkeypatch.setattr(P.S,'load_candidates',lambda root:rows)
    monkeypatch.setattr(P.S,'load_strategies',lambda:{})
    monkeypatch.setattr(SC,'rank_order',lambda *a: (['C1','C2'],{}))
    m.write(tmp_path/'screening/monthly-private.json',[{'pmid':'2','abstract':'Private source text'}])
    bundle=P.screening_bundle(tmp_path,ta_limit=1)
    assert [r['id'] for r in bundle['candidates']]==['C2']
    assert bundle['candidates'][0]['abstract']=='Private source text'


def test_zero_new_records_does_not_add_full_query_hits_to_coverage():
    before = S.prisma_counts([], [{'database':'pubmed','retrieved':100,'hits':100}])
    after = S.prisma_counts([], [{'database':'pubmed','retrieved':100,'hits':100},
                                {'database':'pubmed','retrieved':0,'hits':4502}])
    assert before == after
    # Older imports without an explicit retrieved count still use recorded hits.
    fallback = S.prisma_counts([], [{'database':'pubmed','hits':100}])
    assert before == fallback
