import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from dysphagia_scope import link_issue, validate_links


def test_general_clinical_variable_does_not_inherit_a_swallowing_scale():
    assert link_issue('scale_version', 'ischemic stroke', 'PAS is an ordinal scale.')
    assert link_issue('assessment_method', 'tracheostomy', 'FOIS was obtained by telephone follow-up.')
    assert link_issue('assessment_method', 'pontine infarction group', 'MRI confirmed lesion location.') is None


def test_scope_and_timing_distinguish_measures_and_followup():
    assert link_issue('aggregation', 'PAS, PR and MSS scores', 'The highest PAS and PR scores were analysed.')
    assert link_issue('aggregation', 'PAS and PR scores', 'The highest PAS and PR scores were analysed.') is None
    assert link_issue('assessment_timing', 'PAS scores', 'The SLP screened possible dysphagia after admission.')
    assert link_issue('assessment_timing', 'oral feeding', 'Baseline evaluation occurred after admission.')
    assert link_issue('assessment_timing', 'oral feeding', 'FOIS was obtained by telephone follow-up within a year.') is None
    assert link_issue('assessment_timing', 'pharyngeal total scores', 'VFSS was performed within 48 h.') is None


def test_scope_check_retains_rejected_evidence_and_recovers_explicit_method_timing():
    method = {'text': 'FOIS was obtained by telephone follow-up within a year.', 'source_id': 'M'}
    wrong = {'text': 'The SLP screened possible dysphagia after admission.', 'source_id': 'W'}
    sources = {v['source_id']: {'source': {'text': v['text']}} for v in [method, wrong]}
    u = {'id': 'U1', 'outcome': {'text': 'oral feeding'}, 'exposure': {'text': 'group'}, 'flags': [],
         'swallowing_measurement': {'assessment_method': copy.deepcopy(method), 'assessment_timing': copy.deepcopy(wrong)},
         'exposure_measurement': {}, 'measurement_evidence': {
             'swallowing_measurement.assessment_method': [copy.deepcopy(method)],
             'swallowing_measurement.assessment_timing': [copy.deepcopy(wrong)]}}
    audit = validate_links([u], sources)
    assert u['swallowing_measurement']['assessment_timing'] == method
    assert audit[0]['held_values'][0]['proposed'] == wrong
    assert u['status'] == 'requires_resolution'
    before = copy.deepcopy(u)
    validate_links([u], sources)
    assert u == before
