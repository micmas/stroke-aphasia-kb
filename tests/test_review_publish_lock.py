import gzip,json,sqlite3,sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from review_publish_lock import publication_lock
from sync_review_aids import check_existing_packets

def test_publishers_cannot_overlap_and_failure_releases_lock():
 db=sqlite3.connect(':memory:');db.row_factory=sqlite3.Row
 def query(sql,params=()):return [dict(x) for x in db.execute(sql,params).fetchall()]
 with pytest.raises(ValueError,match='upload failed'):
  with publication_lock(None,query):
   with pytest.raises(RuntimeError,match='Another review publisher'):
    with publication_lock(None,query):pytest.fail('Concurrent publication allowed')
   raise ValueError('upload failed')
 with publication_lock(None,query):pass
 assert query('SELECT * FROM review_publication_lock')==[]

def test_publication_refuses_changed_evidence_in_existing_batch():
 original={'paper':{'sha256':'source'},'findings':[{'id':'a','claim':'original'}],'bindings':{'a':{'digest':'old'}}}
 class Store:
  def call(self,*args):return gzip.compress(json.dumps(original).encode())
 def objects(packet):return {'batch/reviewer.json':(json.dumps(packet).encode(),'application/json',True)}
 same=json.loads(json.dumps(original));same['paper']['annotated_pdf']='/marked.pdf'
 check_existing_packets(Store(),objects(same))
 same['findings'][0]['claim']='changed evidence'
 with pytest.raises(ValueError,match='new versioned batch'):check_existing_packets(Store(),objects(same))
