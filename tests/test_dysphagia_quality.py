import sys
from pathlib import Path
import jsonschema
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from dysphagia_quality import issues, valid_statement, statement_schema, screen_candidates


def test_review_table_rows_are_secondary_and_bundled_outcomes_are_flagged():
    unit = {'origin': 'prior_study', 'relation': 'intervention_contrast',
            'exposure': {'text': 'Real rTMS'}, 'outcome': {'text': 'swallow reaction time, AP scores and residue'},
            'table_ids': ['T1'], 'evidence_ids': ['P4']}
    codes = {x['id'] for x in issues(unit, {'P4': {'text': 'Multiple studies in table'}})}
    assert {'secondary_result','outcome_separation','clinical_statement','treatment_comparison','table_result_scope'} <= codes
    original={'units':[unit], 'accounting':{'P4':'represented'}}
    result, held=screen_candidates(original)
    assert result['units']==[] and result['accounting']['P4']=='prior_study'
    assert held[0]['origin']==unit['origin'] and original['accounting']['P4']=='represented'
    assert held[0]['quality_holds'] and 'quality_holds' not in unit


def test_current_synthesis_is_not_discarded_when_it_shares_a_passage():
    prior={'origin':'prior_study','evidence_ids':['P1']}
    synthesis={'origin':'current_study','evidence_ids':['P1'],'outcome':{'text':'pooled dysphagia severity'}}
    result,held=screen_candidates({'units':[prior,synthesis],'accounting':{'P1':'represented'}})
    assert result['units']==[synthesis] and held[0]['origin']==prior['origin']
    assert result['accounting']['P1']=='represented'


def test_statement_needs_linked_result_and_valid_sources_not_just_fluent_text():
    statement={'text':'Participants had lower residue scores after treatment; there was no control group.',
               'result_ids':['P1'],'population_ids':[],'comparison_ids':['P2'],'timing_ids':[],
               'qualification_ids':['P2'],'missing_details':['magnitude']}
    jsonschema.validate(statement,statement_schema({'P1','P2'}))
    unit={'clinical_statement':statement,'evidence_ids':['P1']}
    assert valid_statement(unit,{'P1':{},'P2':{}})
    assert not valid_statement(unit,{'P1':{}})
    unit['evidence_ids']=['P3']
    assert not valid_statement(unit,{'P1':{},'P2':{}})
    statement['text']='Real rTMS → lower residue score in participants'
    assert not valid_statement(unit,{'P1':{},'P2':{}})


def test_one_airway_construct_is_not_split_because_of_the_word_and():
    unit={'origin':'current_study','outcome':{'text':'penetration and aspiration score'}}
    assert 'outcome_separation' not in {x['id'] for x in issues(unit,{})}


def test_separate_scales_and_physiology_components_are_not_a_single_result():
    for label in ('PAS scores, PR scores, and MSS scores', 'laryngeal elevation and tongue base retraction', 'VFSS and WST'):
        assert 'outcome_separation' in {x['id'] for x in issues({'outcome':{'text':label}}, {})}
    assert 'methodological_endpoint' in {x['id'] for x in issues({'outcome':{'text':'allocation concealment and selective reporting'}}, {})}
    unit={'origin':'current_study','outcome':{'text':'PAS scores, PR scores, and MSS scores'},'evidence_ids':['P1']}
    result,held=screen_candidates({'units':[unit],'accounting':{'P1':'represented'}})
    assert result['units']==[] and held and result['accounting']['P1']=='unresolved'


def test_modality_is_not_mistaken_for_a_second_outcome():
    assert 'outcome_separation' not in {x['id'] for x in issues({'outcome': {'text': 'PAS score on VFSS'}}, {})}


def test_sample_only_placeholders_and_multiple_comparisons_are_held():
    units=[{'origin':'current_study','evidence_ids':['P1'],'outcome':{'text':''}},
           {'origin':'current_study','evidence_ids':['P2'],'outcome':{'text':'time to oral feeding'},
            'exposure':{'text':'infratentorial versus supratentorial, PAS > 5 versus <= 5'}}]
    result,held=screen_candidates({'units':units,'accounting':{'P1':'represented','P2':'represented'}})
    assert not result['units'] and len(held)==2
    assert result['accounting']=={'P1':'unresolved','P2':'unresolved'}
    assert {h['id'] for u in held for h in u['quality_holds']} == {'candidate_structure','comparison_separation'}


def test_background_does_not_become_a_result_when_reviewer_changes_its_origin():
    unit={'origin':'current_study','evidence_ids':['P1'], 'outcome':{'text':'dysphagia'},
          'clinical_statement':{'text':'Stimulation has been applied experimentally in the treatment of dysphagia.'}}
    sources={'P1':{'classifications':{'A':'methods','B':'author_interpretation'}}}
    data={'units':[unit],'accounting':{'P1':'represented'}}
    result,held=screen_candidates(data,sources)
    assert not result['units'] and held[0]['quality_holds'][0]['id']=='result_attribution'
    sources['P1']['classifications']['A']='current_result'
    assert screen_candidates(data,sources)[0]['units']==[unit]
    sources['P1']['classifications']['A']='uncertain'
    assert screen_candidates(data,sources)[0]['units']==[unit]


def test_statement_cannot_hide_extra_outcomes_behind_a_single_label():
    u={'origin':'current_study','exposure':{'text':'infratentorial stroke'},'outcome':{'text':'PR scores'},
       'evidence_ids':['P1'],'clinical_statement':{'text':'PR scores, PAS scores and Murray secretion scores were higher in this group.'}}
    assert 'statement_scope' in {x['id'] for x in issues(u,{})}
    u['exposure']['text']='PAS scores';u['outcome']['text']='PR score'
    u['clinical_statement']['text']='Higher PAS scores were associated with higher PR scores in patients with stroke.'
    assert 'outcome_separation' not in {x['id'] for x in issues(u,{})}
    u['clinical_statement']['text']='Residue was higher in lobar stroke compared to deep stroke, whereas no difference was observed between brainstem and cerebellar stroke.'
    assert 'statement_scope' in {x['id'] for x in issues(u,{})}


def test_age_group_description_is_context_but_age_predictor_is_retained():
    assert 'study_characteristics' in {x['id'] for x in issues({'outcome':{'text':'mean age (±SD)'}},{})}
    assert 'study_characteristics' not in {x['id'] for x in issues({'exposure':{'text':'age'},'outcome':{'text':'dysphagia'}},{})}


def test_missing_context_cannot_be_reported_as_complete():
    unit = {'origin': 'current_study', 'outcome': {'text': 'aspiration score'},
        'evidence_ids': ['P1'], 'clinical_statement': {
            'text': 'Aspiration scores were lower in the measured group.',
            'result_ids': ['P1'], 'population_ids': [], 'timing_ids': [],
            'comparison_ids': [], 'qualification_ids': [], 'missing_details': []}}
    assert sum(x['id'] == 'statement_context' for x in issues(unit, {'P1': {}})) == 2
    unit['clinical_statement']['missing_details'] = ['population', 'timing']
    assert 'statement_context' not in {x['id'] for x in issues(unit, {'P1': {}})}

def test_rewriting_a_comparison_as_a_standalone_auc_stays_blocked():
    unit={'origin':'current_study','relation':'incremental_added_set',
          'exposure':{'text':'Cp+PA+ipsilateral MEP'},'outcome':{'text':'PSD'},
          'evidence_ids':['P1'],'clinical_statement':{'text':'The three-indicator model had an AUC of 0.939 for PSD status.'}}
    assert 'statement_scope' in {x['id'] for x in issues(unit,{})}


def test_writer_uncertainty_cannot_be_hidden_by_a_fluent_sentence():
    unit={'origin':'current_study','relation':'association','exposure':{'text':'age'},'outcome':{'text':'dysphagia'},
          'evidence_ids':['P1'],'statement_scope_status':'needs_split','statement_source_concerns':['Two separate coefficients were bundled.'],
          'clinical_statement':{'text':'Age was associated with dysphagia after stroke.'}}
    assert 'statement_scope' in {x['id'] for x in issues(unit,{})}
