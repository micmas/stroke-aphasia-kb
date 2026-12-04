import hashlib,json,sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from sync_review_aids import prepare

def fixture(tmp_path):
    batch=tmp_path/'dysphagia-batch-test'; key='DYS_0123456789abcdef'
    folder=batch/'review'/key;folder.mkdir(parents=True)
    pdf=batch/'source.pdf';pdf.write_bytes(b'%PDF-original')
    (batch/'manifest.json').write_text(json.dumps({'chapter':'dysphagia','papers':[{'key':key,'record_id':key.replace('_','-'),'title':'Test','pdf':str(pdf),'pdf_sha256':hashlib.sha256(pdf.read_bytes()).hexdigest()}]}))
    (folder.parent/'batch-status.json').write_text(json.dumps({'papers':[{'paper':key,'status':'requires_revision'}]}))
    (folder/'audit.json').write_text('{"coverage_issues":["unresolved"]}')
    (folder/'review.html').write_text(f'<html><body><a href="{pdf.as_uri()}#page=2">Original PDF</a><p>Exact α quotation</p></body></html>')
    (folder/'evidence.json').write_text('{"passages":[]}')
    (folder/'proposals.json').write_text('{"units":[]}')
    return batch,pdf

def test_dependencies_preserve_bytes_and_reports_remain_unapproved(tmp_path):
    batch,pdf=fixture(tmp_path);objects,entries=prepare(batch)
    report=next(v[0].decode() for k,v in objects.items() if k.endswith('review.html'))
    assert 'file://' not in report and '#page=2' in report and 'Exact α quotation' in report
    assert any(data==pdf.read_bytes() for data,_,_ in objects.values())
    assert entries[0]['approved'] is False
    assert next(data for k,(data,_,_) in objects.items() if k.endswith('audit.json'))==b'{"coverage_issues":["unresolved"]}'

def test_changed_source_fails_before_upload(tmp_path):
    batch,pdf=fixture(tmp_path);pdf.write_bytes(b'changed')
    with pytest.raises(ValueError,match='Source PDF changed'):prepare(batch)

def test_fragment_report_gets_navigation(tmp_path):
    batch,_=fixture(tmp_path);p=next((batch/'review').glob('*/review.html'))
    p.write_text('<!doctype html><title>Review</title><h1>Source review</h1>')
    objects,_=prepare(batch)
    report=next(v[0].decode() for k,v in objects.items() if k.endswith('review.html'))
    assert 'Back to draft review' in report and 'Open source-check audit' in report

def test_upload_registration_uses_the_exact_reviewed_packet_and_rejects_source_replacement(tmp_path):
    from sync_review_aids import register_packets
    value={'chapter':'dysphagia','paper':{'id':'DYS-0123456789abcdef','sha256':'original'},'findings':[],'bindings':{}}
    objects={'review-aids/batch/paper/reviewer.json':(json.dumps(value).encode(),'application/json',True)}
    assert register_packets(tmp_path,objects)==1
    target=tmp_path/'chapters/dysphagia/packets/DYS_0123456789abcdef.json'
    assert json.loads(target.read_text())==value
    value['paper']['sha256']='replacement'
    objects['review-aids/batch/paper/reviewer.json']=(json.dumps(value).encode(),'application/json',True)
    with pytest.raises(ValueError,match='Source PDF differs'):register_packets(tmp_path,objects)
    assert json.loads(target.read_text())['paper']['sha256']=='original'
