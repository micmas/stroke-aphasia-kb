"""Review gates prevent unsupported labels and interpretation escaping unflagged."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from relationship_review import gate_unit, worklist, proposal_schema
import jsonschema


def fixture(text, tags=()):
    row = {'evidence_id': 'P1', 'source': {'text': text, 'page': 1},
           'classifications': {'A': 'current_result', 'B': 'current_result'},
           'search_tags': tags}
    unit = {'evidence_ids': ['P1'], 'qualifier_ids': [], 'context_ids': [], 'table_ids': [],
            'exposure': {'text': 'age', 'source_id': 'P1'},
            'outcome': {'text': 'score', 'source_id': 'P1'}, 'roles': [],
            'direction': 'not_stated', 'direction_source_id': '', 'effect_unit': 'individual',
            'relation': 'association', 'origin': 'current_study', 'result_status':'reported_detected',
            'outcome_type':'status_at_assessment'}
    return row, unit


def test_joint_model_statistic_is_not_individual_age_effect():
    row, unit = fixture('The model with age explained score variance (R2 = 0.5).')
    flags, _ = gate_unit(unit, {'P1': row}, {'P1'}, {})
    assert 'possible_joint_as_individual' in flags
    unit['exposure']['text'] = 'education'
    assert 'nonverbatim_or_missing_label' in gate_unit(unit, {'P1': row}, {'P1'}, {})[0]


def test_feature_importance_and_unpublished_claims_remain_flagged():
    row, unit = fixture('Unpublished age feature importance predicted score.', ['model_explanation', 'unpublished_claim'])
    flags, _ = gate_unit(unit, {'P1': row}, {'P1'}, {})
    assert 'model_explanation_not_lesion_effect' in flags
    assert 'interpretation_or_unpublished_only' in flags


def test_held_table_cannot_be_bypassed_via_text_layer():
    row, unit = fixture('age score 0.01 0.03')
    row['classifications'] = {'A': 'table_or_figure', 'B': 'current_result'}
    tables = {'TABLE-3-page-1-1': {'status': 'requires_source_resolution', 'A': {'source': {'pdf_page': 1}}}}
    flags, linked = gate_unit(unit, {'P1': row}, {'P1'}, tables)
    assert 'held_table:TABLE-3-page-1-1' in flags and linked == list(tables)


def test_worklist_never_drops_unclassified_or_long_passages():
    row, _ = fixture('x' * 13000)
    row['classifications'] = {'A': None, 'B': None}
    second = dict(row, evidence_id='P2')
    rows, windows = worklist({'passages': [row, second]})
    assert [r['evidence_id'] for w in windows for r in w] == ['P1', 'P2']


def test_target_evidence_requirement_does_not_force_optional_context_or_tables():
    schema = proposal_schema({'P1'}, {'P1', 'C1'})
    p = schema['properties']['units']['items']['properties']
    jsonschema.validate(['P1'], p['evidence_ids'])
    for key in ['qualifier_ids','context_ids','table_ids']:
        jsonschema.validate([], p[key])
    try:
        jsonschema.validate(['C1'], p['evidence_ids'])
    except jsonschema.ValidationError:
        pass
    else:
        raise AssertionError('Context-only ID accepted as target evidence')


def test_whole_model_p_value_does_not_verify_an_added_variable():
    row, unit = fixture('If age was added, the score model explained 71% (F = 10, P < 0.001).')
    unit.update(relation='incremental_added_set', effect_unit='added_set', result_status='reported_detected')
    assert 'increment_test_not_shown' in gate_unit(unit, {'P1':row}, {'P1'}, {})[0]


def test_context_outcome_and_author_claim_cannot_look_unflagged():
    row, unit = fixture('age was related to the outcome')
    row['contains_author_implication'] = True
    context, _ = fixture('score and change score were measured')
    unit['outcome'] = {'text': 'change score', 'source_id': 'C1'}
    unit['context_ids'] = ['C1']
    flags, _ = gate_unit(unit, {'P1': row, 'C1': context}, {'P1'}, {})
    assert 'outcome_label_from_context_check_analysis' in flags
    assert 'discussion_or_author_claim_check' in flags


def test_separate_univariate_results_cannot_look_like_one_joint_model():
    row, unit = fixture('age and volume predicted score (R2 = .2 and .3, respectively).')
    unit['exposure']['text'] = 'age and volume'
    unit['effect_unit'] = 'whole_model'
    assert 'possible_merged_separate_analyses' in gate_unit(unit, {'P1': row}, {'P1'}, {})[0]
    unit['effect_unit'] = 'individual'
    assert 'possible_merged_separate_analyses' in gate_unit(unit, {'P1': row}, {'P1'}, {})[0]
    unit['outcome'] = {'text': 'accuracy', 'source_id': 'P1'}
    unit['direction'] = 'positive'
    assert 'model_metric_direction_not_clinical_effect' in gate_unit(unit, {'P1': row}, {'P1'}, {})[0]


def test_metric_direction_distinguishes_model_metrics_from_clinical_performance():
    row, unit = fixture('age predicts score')
    unit['direction'] = 'positive'
    for label, expected in [('accuracies', True), ('model performance', True),
                            ('language performance', False), ('naming performance', False)]:
        unit['outcome']['text'] = label
        flags, _ = gate_unit(unit, {'P1': row}, {'P1'}, {})
        assert ('model_metric_direction_not_clinical_effect' in flags) == expected


def test_frame_windows_preserve_all_sources_and_merge_disagreement(monkeypatch, tmp_path):
    import relationship_review as r
    seen = []
    def fake(prompt, schema, directory, model, host, budget):
        ids = schema['$defs']['source_id']['enum']
        seen.extend(ids)
        assert len(ids) <= 24
        assert schema['properties']['slots']['properties']['analysed_sample']['uniqueItems']
        directory.mkdir(parents=True)
        return {'slots': {k: ids[:1] for k in r.FRAME_SLOTS},
                'outcome_type': 'change_from_baseline' if len(seen) > 24 else 'status_at_assessment',
                'imaging_vs_outcome': 'not_stated', 'validation_type': 'not_stated'}
    monkeypatch.setattr(r, 'call', fake)
    rows = [{'evidence_id': f'P{i}', 'source': {'text': 'example', 'page': 1}} for i in range(50)]
    frame = r.select_frame(rows, tmp_path, 'test', 'local', 4000)
    assert set(seen) == {row['evidence_id'] for row in rows}
    assert frame['outcome_type'] == 'both_reported'


def test_retry_preserves_invalid_response_and_validates_plain_json(monkeypatch, tmp_path):
    import relationship_review as r
    attempts = []
    def fake(prompt, **kwargs):
        attempts.append(kwargs['fmt'])
        return {'text': '{broken' if len(attempts) == 1 else '{"value": 3}'}
    monkeypatch.setattr(r, 'chat', fake)
    schema = {'type': 'object', 'properties': {'value': {'type': 'integer'}}, 'required': ['value']}
    assert r.call('test', schema, tmp_path / 'call', 'test', 'local', 100)['value'] == 3
    assert attempts == [schema, 'json']
    assert (tmp_path / 'call/attempt-1/raw.json').read_text() == '{broken'
    assert (tmp_path / 'call/raw.json').read_text() == '{"value": 3}'


def test_pdf_control_character_encoding_preserves_content_and_raw(monkeypatch, tmp_path):
    import json
    import relationship_review as r
    raw = '{"label":"group\x03stimulus", "source_id":"P1"}'
    monkeypatch.setattr(r, 'chat', lambda *a, **kw: {'text': raw})
    schema = r.obj({'label': r.TEXT, 'source_id': r.enum(['P1'])})
    output = tmp_path / 'call'
    result = r.call('source', schema, output, 'test', 'local', 100)
    assert result == json.loads(raw, strict=False)
    assert (output / 'raw.json').read_text() == raw
    assert json.loads((output / 'encoding-repaired.json').read_text()) == result
    meta = json.loads((output / 'meta.json').read_text())
    assert meta['json_encoding_repair']['characters'][0]['codepoint'] == 3
    assert meta['json_encoding_repair']['sha256'] == r.digest(output / 'encoding-repaired.json')
    assert json.loads((output / 'selected-attempt.json').read_text())['attempt'] == 1


def test_encoding_repair_does_not_accept_duplicate_keys_or_invalid_source(monkeypatch, tmp_path):
    import pytest
    import relationship_review as r
    from strict_data import DuplicateKeyError
    schema = r.obj({'label': r.TEXT, 'source_id': r.enum(['P1'])})
    cases = [('{"label":"a\x03", "label":"b", "source_id":"P1"}', DuplicateKeyError),
             ('{"label":"a\x03", "source_id":"P2"}', jsonschema.ValidationError)]
    for i, (raw, error) in enumerate(cases):
        monkeypatch.setattr(r, 'chat', lambda *a, **kw: {'text': raw})
        with pytest.raises(error):
            r._call_once('source', schema, tmp_path / str(i), 'test', 'local', 100)


def test_dysphagia_keeps_literal_selection_and_prior_study_holds():
    from relationship_review import proposal_prompt, chapter_candidates
    row, unit = fixture('Higher age was associated with higher aspiration scores after stroke.')
    unit.pop('roles')
    schema = proposal_schema({'P1'}, {'P1'}, chapter='dysphagia')
    assert schema == proposal_schema({'P1'}, {'P1'})
    data = {'units': [unit], 'accounting': {'P1': 'represented'}}
    jsonschema.validate(data, schema)
    assert 'NO summaries' in proposal_prompt('dysphagia')
    unit['origin'] = 'prior_study'
    screened, held = chapter_candidates(data, {'P1': row}, 'dysphagia')
    assert not screened['units'] and len(held) == 1
    assert screened['accounting']['P1'] == 'prior_study'
    assert chapter_candidates(data, {'P1': row}) == (data, [])


def test_repeated_source_id_padding_is_collapsed_without_hiding_other_errors(monkeypatch, tmp_path):
    import json
    import pytest
    import relationship_review as r
    ids = {'type': 'array', 'items': r.enum(['P1', 'P2']), 'maxItems': 8, 'uniqueItems': True}
    schema = r.obj({'slots': r.obj({'limitations': ids, 'sample': ids})})
    raw = '{"slots":{"limitations":["P2","P2","P2","P1","P2"],"sample":["P1"]}}'
    monkeypatch.setattr(r, 'chat', lambda *a, **kw: {'text': raw})
    output = tmp_path / 'call'
    result = r.call('source', schema, output, 'test', 'local', 100)
    assert result == {'slots': {'limitations': ['P2', 'P1'], 'sample': ['P1']}}
    assert (output / 'raw.json').read_text() == raw
    meta = json.loads((output / 'meta.json').read_text())
    assert meta['repeated_id_collapse'] == [
        {'path': '/slots/limitations', 'original_length': 5, 'kept': ['P2', 'P1']}]
    assert json.loads((output / 'selected-attempt.json').read_text())['attempt'] == 1
    # An unknown identifier is still rejected after repeats are collapsed.
    monkeypatch.setattr(r, 'chat', lambda *a, **kw: {'text': '{"slots":{"limitations":["P3","P3"],"sample":[]}}'})
    with pytest.raises(jsonschema.ValidationError):
        r._call_once('source', schema, tmp_path / 'bad', 'test', 'local', 100)
