"""Synthetic workflow checks, not an evaluation of clinical extraction accuracy."""
import copy
import csv
import hashlib
import json
from pathlib import Path
import re
import os
import subprocess
import sys

import jsonschema
import pymupdf
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import batch_dual_extract as batch
import extraction_chapters as chapters
import prepare_dysphagia_batch as preparation
import relationship_review as review

PAPER = 'DYS-0123456789abcdef'
OTHER = 'DYS-fedcba9876543210'


@pytest.mark.parametrize('selection', [[], ['--snapshot', 'unused.json'], ['--decisions-csv', 'unused.csv']])
def test_terminal_launcher_accepts_offline_selection_on_system_bash(selection):
    root = Path(__file__).resolve().parents[1]
    env = dict(os.environ, STROKE_KB_PYTHON=sys.executable, STROKE_KB_WRANGLER='/unused')
    result = subprocess.run(['/bin/bash', str(root/'prepare-dysphagia.command'), *selection, '--help'],
                            text=True, capture_output=True, env=env)
    assert result.returncode == 0, result.stderr
    assert '--snapshot' in result.stdout


def decision(stage='full_text', value='include', reviewer='reviewer', record=PAPER):
    return dict(id=record, stage=stage, decision=value, reviewer=reviewer)


def snapshot(*extra):
    return {'chapter': 'dysphagia', 'captured_at': '2026-11-30T00:00:00+00:00',
            'decisions': [decision('title_abstract'), decision(), *extra]}


def source(tmp_path):
    pdf = tmp_path / (PAPER + '_Synthetic.pdf')
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((40, 60), 'Synthetic test fixture. FEES measured PAS with 5 mL thin liquid.')
        doc.save(pdf)
    pdf.with_suffix('.source.json').write_text(json.dumps({
        'id': PAPER, 'source': {'sha256': hashlib.sha256(pdf.read_bytes()).hexdigest(), 'licence': 'cc-by'}}))
    return pdf


def empty_measurement():
    return {field: {'text': '', 'source_id': ''} for field in chapters.FIELDS}


@pytest.mark.parametrize('stage,value,expected', [
    ('full_text', 'include', True), ('full_text', 'pending', False),
    ('full_text', 'unsure', False), ('full_text', 'exclude', False),
    ('title_abstract', 'include', False)])
def test_full_text_gate(stage, value, expected):
    rows = [decision('title_abstract')]
    if stage == 'full_text':
        rows.append(decision(stage, value))
    assert preparation.eligible({'decisions': rows}, PAPER) is expected


@pytest.mark.parametrize('conflict', [decision(value='exclude', reviewer='other'),
                                      decision(value='unsure', reviewer='other'),
                                      decision('title_abstract', 'exclude', 'other')])
def test_conflicting_reviewers_are_held(conflict):
    assert not preparation.eligible(snapshot(conflict), PAPER)


def test_cleared_ta_and_missing_ta_are_held():
    data = snapshot()
    data['decisions'][0]['decision'] = 'pending'
    assert not preparation.eligible(data, PAPER)
    data['decisions'].pop(0)
    assert not preparation.eligible(data, PAPER)


def test_frozen_manifest_binds_screening_pdf_and_chapter(tmp_path, monkeypatch):
    pdf = source(tmp_path)
    manifest = tmp_path / 'manifest.json'
    before = pdf.read_bytes()
    data = preparation.prepare(snapshot(), tmp_path, manifest)
    assert data['papers'][0]['chapter'] == 'dysphagia'
    assert batch.load_manifest(manifest)['papers'][0]['record_id'] == PAPER
    monkeypatch.setattr(batch, 'run_pair', lambda *a, **k: pytest.fail('Preview ran models'))
    assert batch.batch(manifest, tmp_path/'run', ['a', 'b'], profile='relationships') == 0
    assert not (tmp_path/'run').exists()
    with pytest.raises(ValueError, match='Manifest already'):
        preparation.prepare(snapshot(), tmp_path, manifest)
    assert pdf.read_bytes() == before
    data['screening_snapshot']['decisions'][1]['decision'] = 'exclude'
    manifest.write_text(json.dumps(data))
    with pytest.raises(ValueError, match='snapshot checksum'):
        batch.load_manifest(manifest)


def test_wrong_chapter_and_legacy_profile_cannot_run(tmp_path):
    source(tmp_path)
    manifest = tmp_path/'manifest.json'
    data = preparation.prepare(snapshot(), tmp_path, manifest)
    with pytest.raises(ValueError, match='requires the relationships'):
        batch.batch(manifest, tmp_path/'run', ['a', 'b'], profile='analyses')
    data['papers'][0]['chapter'] = 'aphasia'
    manifest.write_text(json.dumps(data))
    with pytest.raises(ValueError, match='chapters'):
        batch.load_manifest(manifest)
    assert not (tmp_path/'run').exists()


def test_missing_changed_or_ambiguous_sources_stay_pending(tmp_path):
    data = preparation.prepare(snapshot(), tmp_path, tmp_path/'missing.json')
    assert not data['papers'] and data['pending'][0]['reason'] == 'Main PDF missing'
    pdf = source(tmp_path)
    pdf.write_bytes(pdf.read_bytes() + b'changed')
    data = preparation.prepare(snapshot(), tmp_path, tmp_path/'changed.json')
    assert not data['papers'] and 'checksum' in data['pending'][0]['reason']
    (tmp_path/'duplicate.source.json').write_text(pdf.with_suffix('.source.json').read_text())
    data = preparation.prepare(snapshot(), tmp_path, tmp_path/'duplicate.json')
    assert not data['papers'] and 'Multiple sources' in data['pending'][0]['reason']


def test_explicit_uploaded_source_mapping_preserves_identity(tmp_path):
    pdf = source(tmp_path)
    mapping = tmp_path/'sources.json'
    mapping.write_text(json.dumps([{'id': PAPER, 'pdf': pdf.name, 'licence_evidence': {'category': 'unknown'}}]))
    result = preparation.prepare(snapshot(), tmp_path/'absent', tmp_path/'manifest.json', mapping)
    assert result['papers'][0]['licence_evidence'] == {'category': 'unknown'}
    assert result['papers'][0]['pdf'] == str(pdf)


def test_exported_csv_and_duplicate_history_rejection(tmp_path):
    path = tmp_path/'decisions.csv'
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=['id', 'stage', 'decision', 'reviewer'])
        writer.writeheader(); writer.writerows(snapshot()['decisions'])
    data = preparation.csv_snapshot(path)
    assert preparation.eligible(data, PAPER)
    assert 'exported CSV only' in data['scope']
    data['decisions'].append(decision(value='exclude'))
    with pytest.raises(ValueError, match='current decisions'):
        preparation.validate_snapshot(data)


def test_remote_snapshot_reads_current_stages_without_writes(monkeypatch):
    import io
    import sqlite3
    import collect_open_access
    database = sqlite3.connect(':memory:')
    database.row_factory = sqlite3.Row
    for table in ('screening_decisions', 'fulltext_decisions'):
        database.execute(f'CREATE TABLE {table} (record_id TEXT, reviewer TEXT, value TEXT)')
    for row in snapshot(decision('title_abstract', record=OTHER))['decisions']:
        table = 'fulltext_decisions' if row['stage'] == 'full_text' else 'screening_decisions'
        database.execute(f'INSERT INTO {table} VALUES (?, ?, ?)', (row['id'], row['reviewer'], json.dumps(row)))
    monkeypatch.setenv('CLOUDFLARE_ACCOUNT_ID', 'test-account')
    monkeypatch.setattr(collect_open_access.R2, 'auth_token', lambda self: 'test-token')
    calls = []
    def query(request, timeout):
        calls.append(request)
        sql = json.loads(request.data)['sql']
        assert sql.startswith('SELECT ') and ';' not in sql
        assert all(word not in sql.upper() for word in ('UPDATE ', 'DELETE ', 'INSERT '))
        rows = [dict(row) for row in database.execute(sql)]
        return io.BytesIO(json.dumps({'success': True, 'result': [{'success': True, 'results': rows}]}).encode())
    monkeypatch.setattr(preparation.urllib.request, 'urlopen', query)
    data = preparation.remote_snapshot()
    assert len(calls) == 1 and len(data['decisions']) == 2
    assert preparation.eligible(data, PAPER)
    assert 'test-token' not in json.dumps(data)
    database.close()


def test_measurement_schema_and_literal_binding():
    values = empty_measurement()
    values['assessment_method'] = {'text': 'FEES', 'source_id': 'P1'}
    values['threshold'] = {'text': 'PAS > 5', 'source_id': 'P1'}
    source = {'P1': {'source': {'text': 'FEES used the reported threshold PAS > 5.'}}}
    jsonschema.validate(values, chapters.measurement_schema({'P1'}))
    assert not chapters.measurement_issues(values, source)
    values['threshold']['text'] = 'PAS >= 6'
    assert 'threshold: not literal' in chapters.measurement_issues(values, source)[0]
    values['threshold'] = {'text': '', 'source_id': 'P1'}
    assert chapters.measurement_issues(values, source)  # empty must have empty source ID
    values['threshold'] = {'text': 'PAS > 5', 'source_id': 'invented'}
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(values, chapters.measurement_schema({'P1'}))
    aphasia = review.proposal_schema({'P1'}, {'P1'})
    dysphagia = review.proposal_schema({'P1'}, {'P1'}, chapter='dysphagia')
    assert 'swallowing_measurement' not in aphasia['properties']['units']['items']['properties']
    jsonschema.Draft202012Validator.check_schema(dysphagia)


def test_cues_preserve_originals_and_do_not_assert_findings():
    rows = [{'source': {'text': 'VFSS and FEES assessed PAS, residue and FOIS with IDDSI textures.'}}]
    original = copy.deepcopy(rows)
    chapters.annotate(rows)
    assert rows[0]['source'] == original[0]['source']
    assert {'instrumental_assessment', 'swallowing_efficiency', 'oral_intake'} <= set(rows[0]['search_tags'])
    assert chapters.rules('aphasia') == ''
    assert chapters.apply_rules('clinical neuroimaging literature knowledge base') == 'clinical neuroimaging literature knowledge base'


def test_literal_table_and_complete_classification_shapes_are_enforced():
    import relationship_evidence as evidence
    table={'table_label':'Table 1','columns':[{'path':['Group']}],
           'rows':[{'path':['Measure'],'cells':['1.123']}],'notes':[],'unresolved':[]}
    jsonschema.validate(table,evidence.literal_table_schema())
    table['columns']=[['Group']]
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(table,evidence.literal_table_schema())
    schema=evidence.classification_schema({'P1','P2'})
    jsonschema.validate({'items':{'P1':'methods','P2':'uncertain'}},schema)
    for items in [{'P1':'methods'},{'P1':'methods','P2':'methods','invented':'methods'}]:
        with pytest.raises(jsonschema.ValidationError):jsonschema.validate({'items':items},schema)


def test_dual_extraction_to_swallowing_review_with_fake_models(tmp_path, monkeypatch):
    import relationship_evidence as evidence
    import review_dual_extract as reviewer
    from convert_relationship_review import load_review

    pdf = source(tmp_path)
    manifest = tmp_path/'manifest.json'
    data = preparation.prepare(snapshot(), tmp_path, manifest)
    prompts = []
    def infer(prompt, *args, **kwargs):
        prompts.append(prompt)
        assert 'white-out' in prompt and 'FOIS' in prompt
        assert 'post-stroke dysphagia literature knowledge base' in prompt
        return {'items': {sid:'current_result' for sid in re.findall(r'\[([^;\n]+); PDF page', prompt)}}
    monkeypatch.setattr(evidence, 'infer_json', infer)
    monkeypatch.setattr(evidence, 'prepare_table_sources', lambda *a: [])
    monkeypatch.setattr(evidence, 'model_identity', lambda model: {'name': model, 'digest': 'digest-' + model})
    run = tmp_path/'run'
    assert batch.batch(manifest, run, ['one', 'two'], execute=True, profile='relationships') == 0
    assert len(prompts) == 2
    row = data['papers'][0]
    frozen_pdf = pdf.read_bytes()
    def fake_call(prompt, schema, directory, *args):
        directory.mkdir(parents=True)
        assert 'white-out' in prompt or 'Select SOURCE PASSAGE IDs' in prompt
        assert 'neuroimaging clinical KB' not in prompt
        if 'slots' in schema['properties']:
            return {'slots': {slot: [] for slot in review.FRAME_SLOTS}, 'outcome_type': 'status_at_assessment',
                    'imaging_vs_outcome': 'not_stated', 'validation_type': 'not_stated'}
        if 'swallowing_measurement' in schema['properties']:
            sid = schema['properties']['swallowing_measurement']['properties']['assessment_method']['items']['enum'][0]
            result = {role: {f: [] for f in chapters.FIELDS} for role in schema['properties']}
            for field in ('assessment_method', 'scale_version', 'bolus_volume'):
                result['swallowing_measurement'][field] = [sid]
            jsonschema.validate(result, schema)
            return result
        if 'accounting' not in schema['properties']:
            return {field: [] for field in schema['properties']}
        ids = list(schema['properties']['accounting']['properties'])
        sid = ids[-1]
        measurement = empty_measurement()
        for field, text in [('assessment_method', 'FEES'), ('scale_version', 'PAS'), ('bolus_volume', '5 mL')]:
            measurement[field] = {'text': text, 'source_id': sid}
        unit = dict(evidence_ids=[sid], qualifier_ids=[], context_ids=[], table_ids=[],
                    exposure={'text': 'FEES', 'source_id': sid}, outcome={'text': 'PAS', 'source_id': sid},
                    relation='descriptive', effect_unit='descriptive', result_status='no_test_reported',
                    outcome_type='status_at_assessment', direction='not_stated', direction_source_id='',
                    origin='current_study', clinical_statement={'text':'', 'result_ids':[], 'population_ids':[], 'comparison_ids':[], 'timing_ids':[], 'qualification_ids':[], 'missing_details':['comparison']})
        assert 'No arrows, endpoint lists or treatment advice' in prompt
        result = {'units': [unit], 'accounting': {key: 'represented' if key == sid else 'unresolved' for key in ids}}
        jsonschema.validate(result, schema)
        return result
    monkeypatch.setattr(review, 'call', fake_call)
    monkeypatch.setattr(reviewer, 'identities', lambda host: {'third': 'digest-third'})
    out = tmp_path/'review'
    review.review_one(run, row, out, 'third', 'http://localhost:11434', 20000, {'third': 'digest-third'})
    state = json.loads((out/'status.json').read_text())
    assert state['chapter'] == 'dysphagia' and state['approved'] is False
    proposals = json.loads((out/'proposals.json').read_text())
    assert '5 mL' in proposals['units'][0]['swallowing_measurement']['bolus_volume']['text']
    assert not any('not literal' in flag for flag in proposals['units'][0]['flags'])
    assert 'Swallowing assessment and outcome' in (out/'review.html').read_text()
    assert 'Not located' in (out/'review.html').read_text()
    assert pdf.read_bytes() == frozen_pdf
    with pytest.raises(ValueError, match='Aphasia draft mapper'):
        load_review(out)
    wrong = dict(row, chapter='aphasia')
    with pytest.raises(ValueError, match='chapter mismatch'):
        review.load_evidence(run, wrong)
    monkeypatch.setattr(chapters, 'rules', lambda chapter: 'changed rules')
    with pytest.raises(ValueError, match='rules changed'):
        review.load_evidence(run, row)


def test_measurement_scope_does_not_transfer_scale_rules_or_recipe_quantities():
    assert chapters.scope_issue('aggregation', 'The highest PAS and PR scores were used.', 'MSS scores')
    assert chapters.scope_issue('aggregation', 'The highest PAS and PR scores were used.', 'PAS scores') is None
    assert chapters.scope_issue('bolus_volume', '166 mL was combined with thickener.', 'VFSS')
    assert chapters.scope_issue('bolus_volume', '5 mL was administered by syringe.', 'VFSS') is None
    assert chapters.scope_issue('bolus_volume', 'Score 5: unable to swallow 30 mL water.', 'VFSS')
    assert chapters.scope_issue('bolus_volume', 'The patient drank 1 mL of water.', 'Pharyngeal total score', 'bedside_screen')
    assert chapters.scope_issue('bolus_volume', 'The patient drank 1 mL of water.', 'Water swallowing screening', 'bedside_screen') is None
    assert chapters.procedure_cue('Diagnosed using an improved water swallowing\nscreening test.') == 'bedside_screen'
    assert chapters.procedure_cue('Video fluoroscopic swallowing study (VFSS) was performed.') == 'instrumental'


def test_whole_paper_measurements_separate_endpoint_from_instrumental_predictor(tmp_path):
    rows = [{'evidence_id': 'P1', 'source': {'page': 1, 'text': 'FEES measured PAS with 5 mL thin liquid.'}},
            {'evidence_id': 'P9', 'source': {'page': 9, 'text': 'Oral feeding was FOIS ≥4 at telephone follow-up.'}}]
    unit = {'id': 'U1', 'exposure': {'text': 'PAS', 'source_id': 'P1'},
            'outcome': {'text': 'Oral feeding', 'source_id': 'P9'}, 'evidence_ids': ['P9'],
            'result_status': 'reported_detected', 'flags': []}
    def call(prompt, schema, *args):
        if 'swallowing_measurement' not in schema['properties']:
            return {field: [] for field in schema['properties']}
        assert 'original=P9; PDF page 9' in prompt and 'original=P1; PDF page 1' in prompt
        args[0].mkdir(parents=True)
        data = {role: {f: [] for f in chapters.FIELDS} for role in schema['properties']}
        data['swallowing_measurement']['assessment_method'] = ['S002']
        data['swallowing_measurement']['threshold'] = ['S002']
        data['exposure_measurement']['assessment_method'] = ['S001']
        jsonschema.validate(data, schema)
        bad = copy.deepcopy(data)
        bad['swallowing_measurement']['threshold'] = ['S001']
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(bad, schema)  # A real source ID is not necessarily a threshold candidate.
        bad = copy.deepcopy(data)
        bad['swallowing_measurement']['assessment_method'] = ['S001']
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(bad, schema)
        return data
    audit = chapters.resolve_measurements([unit], rows, tmp_path, 'fake', 'localhost', 20000, call)
    assert unit['swallowing_measurement']['assessment_method']['text'] == rows[1]['source']['text']
    assert unit['exposure_measurement']['assessment_method']['text'] == rows[0]['source']['text']
    assert unit['swallowing_measurement']['threshold']['text'] == rows[1]['source']['text']
    assert len(unit['measurement_holds']) == 0
    assert unit['swallowing_measurement']['assessment_timing']['source_id'] == 'P9'
    assert unit['measurement_link_basis']['swallowing_measurement.assessment_timing'] == 'same_selected_passage_has_field_cue'
    assert 'P1' in unit['measurement_coverage']['swallowing_measurement.bolus_volume']['candidate_source_ids']
    assert audit[0]['unit_id'] == 'U1'


def test_measurement_context_limit_never_silently_truncates(tmp_path):
    rows = [{'evidence_id': 'P1', 'source': {'page': 1, 'text': 'FEES ' + 'x' * 65001}}]
    unit = {'id': 'U1', 'exposure': {'text': 'FEES', 'source_id': 'P1'},
            'outcome': {'text': 'PAS', 'source_id': 'P1'}, 'evidence_ids': ['P1'],
            'result_status': 'reported_detected', 'flags': []}
    with pytest.raises(ValueError, match='context exceeds'):
        chapters.resolve_measurements([unit], rows, tmp_path, 'fake', 'localhost', 20000,
                                      lambda *a: pytest.fail('Overlong input reached model'))


def test_count_unit_wrapping_preserves_original_headers_and_real_disagreements():
    first = {'columns': [{'path': ['Pharyngeal stage [Cases (%)]']}],
             'rows': [{'path': ['Group A'], 'cells': ['10 (50)']}], 'notes': [], 'unresolved': []}
    second = copy.deepcopy(first)
    second['columns'][0]['path'] = ['Pharyngeal stage', '[Cases (%)]']
    before = copy.deepcopy(second)
    packet = chapters.compare_measurement_table(first, second, 'T', 'Caption', 1)
    assert second == before
    assert packet['facts'][0]['status'] == 'literal_agreement'
    assert packet['facts'][0]['source_B']['column_path'] == ['Pharyngeal stage', '[Cases (%)]']
    assert packet['header_representation_adjustments'][0]['arm'] == 'B'
    second['rows'][0]['cells'][0] = '11 (55)'
    packet = chapters.compare_measurement_table(first, second, 'T', 'Caption', 1)
    assert packet['facts'][0]['status'] == 'disagreement'
    second['columns'][0]['path'] = ['Oropharyngeal stage', '[Cases (%)]']
    packet = chapters.compare_measurement_table(first, second, 'T', 'Caption', 1)
    assert all(f['status'] != 'literal_agreement' for f in packet['facts'])
    # A genuine multilevel header is not flattened just because its words join.
    first['columns'][0]['path'] = ['Treatment', 'Follow-up']
    second['columns'][0]['path'] = ['Treatment Follow-up']
    packet = chapters.compare_measurement_table(first, second, 'T', 'Caption', 1)
    assert not packet.get('header_representation_adjustments')
    assert all(f['status'] != 'literal_agreement' for f in packet['facts'])
