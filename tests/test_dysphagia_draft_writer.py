import copy,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import dysphagia_draft_writer as writer
import relationship_review

def test_prose_writing_cannot_mutate_the_saved_evidence_or_selected_analysis(monkeypatch,tmp_path):
    source={'evidence_id':'P1','source':{'page':1,'text':'Higher age was associated with aspiration in patients after stroke.'},'classifications':{'A':'current_result','B':'current_result'}}
    unit={'id':'U1','origin':'current_study','evidence_ids':['P1'],'qualifier_ids':[],'context_ids':[],
          'exposure':{'text':'age','source_id':'P1'},'outcome':{'text':'aspiration','source_id':'P1'},'relation':'association'}
    original=copy.deepcopy(unit)
    statement=dict(text='Higher age was associated with aspiration in patients after stroke; timing was not established.',result_ids=['P1'],population_ids=['P1'],comparison_ids=[],timing_ids=[],qualification_ids=[],missing_details=['timing','magnitude','uncertainty'])
    def fake_call(prompt,schema,out,model,host,budget,images=None):
        assert model=='existing-reviewer' and images==[b'original page']
        assert 'P1' in schema['properties']['clinical_statement']['properties']['result_ids']['items']['enum']
        return dict(scope='single_result',clinical_statement=statement,source_concerns=[])
    monkeypatch.setattr(relationship_review,'call',fake_call)
    monkeypatch.setattr(writer,'draft_page_images',lambda *args:([b'original page'],[{'pdf_page':1,'sha256':'source'}]))
    result=writer.write_statement(unit,{'P1':source},{}, {},'source.pdf',tmp_path,'existing-reviewer','http://localhost')
    assert unit==original
    for field in ['id','origin','evidence_ids','exposure','outcome','relation']:assert result[field]==original[field]
    assert result['clinical_statement']==statement
    assert result['statement_provenance']['model']=='existing-reviewer'
