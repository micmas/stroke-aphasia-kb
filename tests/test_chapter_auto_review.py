import copy
import hashlib
import json
import sys
from pathlib import Path
import pymupdf
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from chapter_review import apply_record, write_json, public_export
from chapter_auto_review import CHECKS, digest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def automatic(tmp_path, automatic_approval_enabled):
    (tmp_path/'scripts').mkdir()
    (tmp_path/'scripts/validate_chapter_review.mjs').symlink_to(ROOT/'scripts/validate_chapter_review.mjs')
    pdf = tmp_path/'source.pdf'
    doc = pymupdf.open(); page = doc.new_page()
    page.insert_text((50,50),'Age was associated with swallowing score (r=0.42).'); doc.save(pdf); doc.close()
    source_path = 'dysphagia/DYS_0000000000000000/U001'
    finding = dict(id='U001', source_path=source_path, source_status='in_review',
        clinical_source_kind='predictor', proposal_origin='current_study', relationship='association',
        source_id='Age', target='Swallowing score', claim='Age was associated with swallowing score (r=0.42).',
        draft_writing_provenance={'model':'gemma4:26b'},
        source_passages=[dict(page=1,quote='Age was associated with swallowing score (r=0.42).')])
    binding = dict(digest='a'*64, findings=['U001'], obligations=['interpretation'])
    packet = dict(paper=dict(citation='@Test',title='Test',sha256=hashlib.sha256(pdf.read_bytes()).hexdigest()),
        findings=[finding],bindings={source_path:binding})
    packet_path = tmp_path/'chapters/dysphagia/packets/DYS_0000000000000000.json'
    write_json(packet_path,packet)
    review = dict(digest=binding['digest'],verdict='approve',marks=[],
        rationale='The original source reports an observational association with swallowing score.',
        findings={'U001':dict(verdict='agree',passages={'0':'fine'})},
        resolutions={'interpretation':dict(confirmed=True,note='Page 1 reports association, without claiming causality.')})
    path = tmp_path/'logs/auto_review/chapters/test.json'
    vote = dict(checks={k:True for k in CHECKS},review=review,claim_reviewed=finding['claim'],
        numeric_checks=[dict(claim_number='0.42',source_number='0.42',matches=True,page=1,
            source_quote='Age was associated with swallowing score (r=0.42).')])
    audit = dict(reviewer='model:qwen3.8:27b',model_digest='test-model-digest',packet_sha256=digest(packet),
        source_path=source_path,pdf=str(pdf),votes=[copy.deepcopy(vote) for _ in range(3)])
    manifest={'screening_snapshot':{'decisions':[dict(id='DYS-0000000000000000',stage='full_text',decision='include',date='2026-12-07',reviewer='Reviewer')]}}
    manifest_path=tmp_path/'manifest.json';write_json(manifest_path,manifest)
    audit.update(screening_manifest=str(manifest_path),screening_sha256=digest(manifest))
    write_json(path,audit)
    record = dict(id=source_path,chapter='dysphagia',_record=str(path.relative_to(tmp_path)),review=review)
    return tmp_path,record,path,audit,packet_path,packet


def test_model_requires_audit_and_exports_actual_identity(automatic):
    root,record,path,*_ = automatic
    assert apply_record(root,record,'model:qwen3.8:27b',True,True,True)[0]=='blocked'
    assert apply_record(root,record,'model:qwen3.8:27b',True,True,True,automatic_audit=path)[0]=='applied'
    finding = public_export(root)['findings'][0]
    assert finding['review_kind']=='model'
    assert finding['review']['reviewer']=='model:qwen3.8:27b'


@pytest.mark.parametrize('failure',['dissent','truncated','source_changed','packet_changed','same_model','therapy','edited_submission','wrong_claim','missing_number','wrong_number','wrong_numeric_page','screening_changed'])
def test_automatic_boundary_fails_closed(automatic,failure):
    root,record,path,audit,packet_path,packet = automatic
    if failure=='dissent': audit['votes'][1]['checks']['numbers_match']=False
    if failure=='truncated': audit['votes'][1]['truncated_input']=True
    if failure=='source_changed': Path(audit['pdf']).write_bytes(b'changed')
    if failure=='packet_changed': packet['findings'][0]['claim']='Changed claim'
    if failure=='same_model': packet['findings'][0]['draft_writing_provenance']['model']='qwen3.8:27b'
    if failure=='therapy': packet['findings'][0]['clinical_source_kind']='therapy'
    if failure=='edited_submission': record['review']['rationale']='Changed after source review.'
    if failure=='wrong_claim': audit['votes'][0]['claim_reviewed']='An older different claim'
    if failure=='missing_number': audit['votes'][0]['numeric_checks']=[]
    if failure=='wrong_number': audit['votes'][0]['numeric_checks'][0]['source_number']='4.2'
    if failure=='wrong_numeric_page': audit['votes'][0]['numeric_checks'][0]['page']=2
    if failure=='screening_changed': write_json(Path(audit['screening_manifest']),{})
    write_json(path,audit);write_json(packet_path,packet)
    assert apply_record(root,record,'model:qwen3.8:27b',True,True,True,automatic_audit=path)[0]=='blocked'
    assert not list((root/'chapters/dysphagia/approved').glob('*/*.json'))
