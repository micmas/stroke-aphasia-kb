import hashlib,sys
from pathlib import Path
import pymupdf
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from annotate_review_packet import annotated_packet

def test_annotation_is_separate_preserves_source_and_caches(tmp_path):
 source=tmp_path/'paper.pdf';doc=pymupdf.open();page=doc.new_page();page.insert_text((40,60),'A source sentence describing the result.');doc.save(source);doc.close()
 before=source.read_bytes();packet={'paper':{'sha256':hashlib.sha256(before).hexdigest()},'findings':[{'id':'U001','source_passages':[{'quote':'A source sentence describing the result.','page':1,'supports':'claim'}]}]}
 output,report=annotated_packet(packet,source,tmp_path/'cache')
 assert source.read_bytes()==before
 assert len(report['placed'])==1 and report['missed']==[]
 with pymupdf.open(output) as marked:assert len(list(marked[0].annots()))>0
 assert annotated_packet(packet,source,tmp_path/'cache')==(output,report)

def test_annotation_metadata_keeps_existing_review_bindings():
 from sync_dysphagia_annotations import attach_annotations
 original={'paper':{'pdf':'/original.pdf'},'bindings':{'a':{'digest':'checked-version'}},'findings':[{'id':'a','claim':'Existing result'}]}
 result=attach_annotations(original,'/marked.pdf',{'placed':[{}],'missed':[]})
 assert result['bindings']==original['bindings'] and result['findings']==original['findings']
 assert result['paper']['original_pdf']=='/original.pdf'
 assert result['paper']['pdf']==result['paper']['annotated_pdf']=='/marked.pdf'
 revised=attach_annotations(result,'/marked-v2.pdf',{'placed':[{},{}],'missed':[]})
 assert revised['paper']['original_pdf']=='/original.pdf'
 assert revised['bindings']==original['bindings'] and revised['findings']==original['findings']
 cleared=attach_annotations(revised,None,{'placed':[],'missed':[]})
 assert cleared['paper']['pdf']=='/original.pdf' and 'annotated_pdf' not in cleared['paper']
 assert cleared['bindings']==original['bindings'] and cleared['findings']==original['findings']
 assert 'annotated_pdf' not in original['paper']

def test_source_changed_during_annotation_does_not_publish_cache(tmp_path,monkeypatch):
 import annotate_review_packet as module
 source=tmp_path/'source.pdf';doc=pymupdf.open();doc.new_page().insert_text((40,60),'Evidence sentence.');doc.save(source);doc.close()
 original=source.read_bytes();packet={'paper':{'sha256':hashlib.sha256(original).hexdigest()},'findings':[{'id':'U001','source_passages':[{'quote':'Evidence sentence.','page':1,'supports':'claim'}]}]}
 actual=module.annotate
 def changing(draft,snapshot,output,**kwargs):
  assert Path(snapshot).read_bytes()==original
  result=actual(draft,snapshot,output,**kwargs);source.write_bytes(b'changed');return result
 monkeypatch.setattr(module,'annotate',changing)
 with pytest.raises(ValueError,match='changed during annotation'):module.annotated_packet(packet,source,tmp_path/'cache')
 assert list((tmp_path/'cache').iterdir())==[]
 source.write_bytes(original);monkeypatch.setattr(module,'annotate',actual)
 output,_=module.annotated_packet(packet,source,tmp_path/'cache')
 monkeypatch.setattr(module,'annotate',lambda *a,**k:pytest.fail('Valid cache should be reused'))
 assert module.annotated_packet(packet,source,tmp_path/'cache')[0]==output
