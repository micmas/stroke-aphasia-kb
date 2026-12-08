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


def test_applied_approval_and_hold_refresh_empty_queue(tmp_path):
    portal=tmp_path/'portal/dist';(portal/'export').mkdir(parents=True)
    export=portal/'export/stroke-aphasia-kb-drafts.json'
    findings=[{'source_status':'approved','citation':'@A','review_kind':'human'},
              {'source_status':'approved','citation':'@B','review_kind':'model'}]
    export.write_text(json.dumps({'findings':findings}))
    (portal/'drafts.json').write_text(json.dumps({'drafts':{},'exportDigest':'current-export'}))
    (portal/'manifest.json').write_text(json.dumps({'built':'today'}))
    data=json.loads(build(portal,tmp_path).read_text())
    assert data['drafts']==[] and data['draft_papers']==0
    assert data['approved_findings']==2
    assert data['approved_by_kind']=={'human':1,'automatic':1,'unreported':0}
    findings[1]['source_status']='in_review'
    export.write_text(json.dumps({'findings':findings}))
    held=json.loads(build(portal,tmp_path).read_text())
    assert held['approved_findings']==1 and held['approved_papers']==1
    assert held['approved_by_kind']['automatic']==0


def test_model_review_is_not_a_submitted_human_assessment(tmp_path):
    portal=tmp_path/'portal/dist';(portal/'export').mkdir(parents=True)
    (portal/'export/stroke-aphasia-kb-drafts.json').write_text(json.dumps({'findings':[]}))
    (portal/'manifest.json').write_text(json.dumps({'built':'today'}))
    (portal/'drafts.json').write_text(json.dumps({'drafts':{'a':{'digest':'v1','findings':['f1'],'reviews':[
        {'by':'model:local','reviewed_digest':'v1','findings':['f1']},
        {'by':'human:reader','reviewed_digest':'v1','findings':['f1']}]}}}))
    data=json.loads(build(portal,tmp_path).read_text())
    assert [r['reviewer'] for r in data['records']]==['reader']


def test_chapter_approvals_preserve_model_identity_and_unknown_provenance():
    from build_review_progress import approval_totals
    result=approval_totals([
        {'source_status':'approved','citation':'@A','review':{'reviewer':'model:qwen4'}},
        {'source_status':'approved','citation':'@A','review':{'reviewer':'human:reader'}},
        {'source_status':'approved','citation':'@B'},
        {'source_status':'in_review','citation':'@C','review':{'reviewer':'model:qwen4'}}])
    assert result=={'approved_findings':3,'approved_papers':2,
                    'approved_by_kind':{'human':1,'automatic':1,'unreported':1}}


def test_unbound_stale_export_cannot_publish_a_false_empty_queue(tmp_path):
    import pytest
    portal=tmp_path/'portal/dist';(portal/'export').mkdir(parents=True)
    (portal/'export/stroke-aphasia-kb-drafts.json').write_text(json.dumps({'findings':[]}))
    (portal/'manifest.json').write_text(json.dumps({'built':'today'}))
    (portal/'drafts.json').write_text(json.dumps({'drafts':{},'exportDigest':None}))
    with pytest.raises(ValueError,match='unbound export'):
        build(portal,tmp_path)
    assert not (portal.parent/'review-progress.json').exists()
