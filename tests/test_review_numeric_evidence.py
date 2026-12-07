import copy
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from review_numeric_evidence import requirements,validate


def test_numeric_evidence_checks_current_values_and_source_page():
    fm={'findings':[{'id':'f1','citation':'@Paper','claim':'The mean difference was 0.42.','sample':{'n':36}}]}
    text='######## PAPER @Paper ########\n=== PAGE 1 ===\nIn 36 participants, the mean difference was 0.42.'
    result={'overall_verdict':'approve','numeric_evidence':[
        dict(**r,source_number=r['claim_number'],matches=True,page=1,
            source_quote='In 36 participants, the mean difference was 0.42.') for r in requirements(fm)]}
    assert not validate(result,fm,text)
    wrong=copy.deepcopy(fm);wrong['findings'][0]['sample']['n']=3600
    assert validate(result,wrong,text)
    fabricated=copy.deepcopy(result);fabricated['numeric_evidence'][1].update(claim_number='3600',source_number='3600',source_quote='In 3600 participants, the mean difference was 0.42.')
    assert validate(fabricated,wrong,text)
    wrong=copy.deepcopy(result);wrong['numeric_evidence'][0]['page']=2
    assert validate(wrong,fm,text)
    wrong=copy.deepcopy(result);wrong['numeric_evidence'].pop()
    assert validate(wrong,fm,text)
    wrong=copy.deepcopy(result);wrong['numeric_evidence'][0]['source_number']='4.2'
    assert validate(wrong,fm,text)


def test_spelled_cardinals_are_exact_numeric_evidence():
    from review_numeric_evidence import source_contains_number
    assert source_contains_number('Thirty-six English speakers participated.', '36')
    assert source_contains_number('Twelve months after stroke.', '12')
    assert not source_contains_number('Thirty-six English speakers participated.', '3600')
    assert not source_contains_number('Thirty-six English speakers participated.', '3')
    assert not source_contains_number('Thirty-six English speakers participated.', '36.5')
    assert not source_contains_number('Thirty-seven English speakers participated.', '36')


def test_spelled_sample_size_still_requires_correct_page_and_value():
    fm={'findings':[{'id':'f1','citation':'@Paper','sample':{'n':36}}]}
    quote='Thirty-six English speakers participated in the study.'
    text='######## PAPER @Paper ########\n=== PAGE 2 ===\n'+quote
    item=dict(finding_id='f1',field='sample.n',claim_number='36',source_number='36',matches=True,page=2,source_quote=quote)
    assert not validate(dict(overall_verdict='approve',numeric_evidence=[item]),fm,text)
    assert validate(dict(overall_verdict='approve',numeric_evidence=[dict(item,page=1)]),fm,text)
    wrong=copy.deepcopy(fm);wrong['findings'][0]['sample']['n']=3600
    assert validate(dict(overall_verdict='approve',numeric_evidence=[dict(item,claim_number='3600',source_number='3600')]),wrong,text)


def test_cardinal_components_are_not_separate_reported_values():
    from review_numeric_evidence import source_contains_number
    assert not source_contains_number('Thirty-six participants', '6')
    assert not source_contains_number('Thirty-six participants', '30')
    assert not source_contains_number('One hundred and thirty-six participants', '36')
    assert not source_contains_number('One hundred participants', '1')
    assert not source_contains_number('Thirty-six point five', '36')
    assert not source_contains_number('Thirty-six point five', '5')
    assert not source_contains_number('Negative thirty-six', '36')
    assert not source_contains_number('Thirty-six and a half', '36')
    assert source_contains_number('Thirty-six patients and six controls', '6')
