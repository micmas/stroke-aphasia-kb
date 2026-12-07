import copy
import json
import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from chapter_review import apply_record, library, write_json, public_export
ROOT=Path(__file__).resolve().parents[1]

@pytest.fixture
def chapter(tmp_path):
    (tmp_path/'scripts').mkdir()
    (tmp_path/'scripts/validate_chapter_review.mjs').symlink_to(ROOT/'scripts/validate_chapter_review.mjs')
    path='dysphagia/DYS_0000000000000000/U001'
    finding=dict(id='U001',source_path=path,source_status='in_review',source_kind='proposal',
        source_id='Treatment',target='Swallowing score',proposal_origin='current_study',
        claim='The treated participants had lower swallowing scores than controls.',
        source_passages=[dict(page=2,quote='Scores were lower in the treated group.')])
    binding=dict(digest='a'*64,findings=['U001'],obligations=['table'])
    packet=dict(schema='shared-review-v1',chapter='dysphagia',paper=dict(citation='@DYS_0000000000000000',title='Test paper',sha256='source'),findings=[finding],bindings={path:binding})
    write_json(tmp_path/'chapters/dysphagia/packets/DYS_0000000000000000.json',packet)
    record=dict(kind='chapter_review',chapter='dysphagia',id=path,_record='test.json',review=dict(
        digest='a'*64,verdict='approve',marks=[],rationale='',findings={'U001':dict(verdict='agree',passages={'0':'fine'},edits={},added=[])},
        resolutions={'table':dict(confirmed=True,note='Checked original table row and comparison.')}))
    return tmp_path,record,packet

def test_approval_publishes_once_and_removes_matching_draft(chapter):
    root,record,_=chapter
    assert apply_record(root,record,'Reviewer',True,True,True)[0]=='applied'
    assert apply_record(root,record,'Reviewer',True,True,True)[0]=='applied'
    data=library(root)
    assert len(data['approved'])==1
    assert data['packets'][0]['findings'][0]['source_status']=='approved'
    assert len(public_export(root)['findings'])==1
    assert data['approved'][0]['review']['source_digest']=='a'*64

def test_stale_or_unchecked_or_nonapprover_cannot_publish(chapter):
    root,record,_=chapter
    assert apply_record(root,record,'Other',False,True,True)[0]=='blocked'
    wrong=copy.deepcopy(record);wrong['review']['digest']='b'*64
    assert apply_record(root,wrong,'Reviewer',True,True,True)[0]=='stale'
    wrong=copy.deepcopy(record);wrong['review']['findings']['U001']['passages']={}
    assert apply_record(root,wrong,'Reviewer',True,True,True)[0]=='blocked'
    assert library(root)['approved']==[]

def test_saved_assessment_and_changed_rejected_version_remain_unpublished(chapter):
    root,record,packet=chapter
    record['review']['verdict']='agree_defer'
    assert apply_record(root,record,'Reviewer',True,True,True)[0]=='recorded'
    assert not library(root)['approved']
    record['_record']='reject.json';record['review']['verdict']='reject'
    assert apply_record(root,record,'Reviewer',True,True,True)[0]=='applied'
    assert library(root)['packets'][0]['findings'][0]['source_status']=='rejected'
    packet['bindings'][record['id']]['digest']='b'*64
    write_json(root/'chapters/dysphagia/packets/DYS_0000000000000000.json',packet)
    assert library(root)['packets'][0]['findings'][0]['source_status']=='in_review'

def test_distinct_approval_cannot_overwrite_published_evidence(chapter):
    root,record,_=chapter
    apply_record(root,record,'Reviewer',True,True,True)
    record['_record']='different.json'
    assert apply_record(root,record,'Reviewer',True,True,True)[0]=='blocked'


def test_public_export_preserves_automatic_review_provenance(chapter):
    root, record, _ = chapter
    apply_record(root, record, 'Reviewer', True, True, True)
    path = next((root/'chapters/dysphagia/approved').glob('*/*.json'))
    data = json.loads(path.read_text())
    data['review']['reviewer'] = 'model:qwen3.8:27b'
    write_json(path, data)
    assert public_export(root)['findings'][0]['review_kind'] == 'model'
