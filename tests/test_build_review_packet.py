import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from build_review_packet import packet

def test_adapter_retains_quotes_flags_and_unapproved_state(tmp_path):
    paper={'key':'DYS_0123456789abcdef','record_id':'DYS-0123456789abcdef','title':'A study','pdf_sha256':'a'*64}
    (tmp_path/'evidence.json').write_text(json.dumps({'passages':[{'evidence_id':'P1','classifications':{'A':'methods','B':'author_interpretation'},'source':{'text':'Literal source α','page':3}}]}))
    unit={'id':'U001','exposure':{'text':'Lesion location'},'outcome':{'text':'PAS'},'evidence_ids':['P1'],'flags':['Check table'], 'swallowing_measurement':{'metric':{'text':'Exact measurement','source_id':'P1'}}}
    (tmp_path/'proposals.json').write_text(json.dumps({'units':[unit]}));(tmp_path/'audit.json').write_text('{"coverage_issues":["missing result"]}')
    result=packet(paper,tmp_path,'review-aids/batch/'+paper['key']+'/')
    f=result['findings'][0]; b=result['bindings'][f['source_path']]
    assert f['source_status']=='in_review' and f['source_passages'][0]['quote']=='Literal source α'
    assert f['claim']=='' and f['proposal_label']=='Lesion location → PAS'
    assert 'clinical_statement' in b['obligations']
    assert 'result_attribution' in b['obligations']
    assert any(x['id']=='result_attribution' for x in f['clinical_holds'])
    assert f['outcome_measurement']['status']=='needs_source_review'
    assert f['measurement_details'][0]['page']==3
    assert b['approval_requires_passages'] and 'completeness' in b['obligations']
    assert b['reviewer_marks'][-1]['details']==['Check table']
    unit.update(clinical_source_kind='region',clinical_target_kind='impairment')
    (tmp_path/'proposals.json').write_text(json.dumps({'units':[unit]}))
    typed=packet(paper,tmp_path,'review-aids/batch/'+paper['key']+'/')['findings'][0]
    assert typed['source_kind']=='proposal' and typed['clinical_source_kind']=='region'
    assert typed['target_kind']=='impairment' and typed['source_status']=='in_review'
    first=b['digest'];(tmp_path/'audit.json').write_text('{"coverage_issues":["new concern"]}')
    assert packet(paper,tmp_path,'review-aids/batch/'+paper['key']+'/')['bindings'][f['source_path']]['digest']!=first
