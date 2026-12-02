import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from build_review_progress import build

def test_private_baseline_uses_bound_drafts_and_keeps_approval_separate(tmp_path):
    portal=tmp_path/'portal/dist';(portal/'export').mkdir(parents=True)
    (portal/'export/stroke-aphasia-kb-drafts.json').write_text(json.dumps({'findings':[{'source_status':'approved','citation':'@A'},{'source_status':'in_review','citation':'@B'}]}))
    (portal/'drafts.json').write_text(json.dumps({'drafts':{'drafts/b.md':{'digest':'v1','findings':['f1']}}}))
    (portal/'manifest.json').write_text(json.dumps({'built':'today','approvers':['owner']}))
    inbox=tmp_path/'logs/portal/inbox';inbox.mkdir(parents=True)
    (inbox/'one.json').write_text(json.dumps({'kind':'verdict','id':'drafts/b.md','verdict':'approve','reviewer':'owner','draft_digest':'v1'}))
    result=build(portal,tmp_path);data=json.loads(result.read_text())
    assert not result.is_relative_to(portal)
    assert data['approved_findings']==1
    assert data['approved_papers']==1
    assert data['drafts'][0]['digest']=='v1'
    assert data['records'][0]['verdict']=='approve'
