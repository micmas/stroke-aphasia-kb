from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from draft_table_context import table_context

def test_mismatched_saved_headers_are_exposed_without_silent_realignment():
    a={'columns':[{'path':['AUC']},{'path':['P']}],'rows':[{'path':['joint model'],'cells':['0.985','<0.001']}]}
    b={'columns':[{'path':['Variable']},{'path':['AUC']},{'path':['P']}],'rows':[{'path':['joint model'],'cells':['0.985','<0.001']}]}
    table={'table_id':'TABLE-5','status':'requires_source_resolution','error':'Row/header width mismatch','A':{'source':{'pdf_page':11},'matrix':a},'B':{'source':{'pdf_page':11},'matrix':b}}
    result=table_context({'TABLE-5':table},[11])[0]
    assert result['A']==a and result['B']==b
    assert result['error']=='Row/header width mismatch'
    assert result['approved'] is False
    assert table_context({'TABLE-5':table},[10])==[]

def test_conflicting_values_keep_their_original_row_and_column_addresses():
    a={'row_path':['SD'],'column_path':['P value'],'raw':'0.378','row_cells':[]}
    b={**a,'raw':'0.016'}
    table={'table_id':'T','pdf_page':10,'facts':[{'fact_id':'T:1','status':'disagreement','source_A':a,'source_B':b}]}
    cell=table_context({'T':table},[10])[0]['cells'][0]
    assert cell['A']['raw']=='0.378' and cell['B']['raw']=='0.016'
    assert cell['A']['row_path']==['SD'] and cell['A']['column_path']==['P value']
    assert cell['status']=='disagreement'
