"""Synthetic software checks; no claim of real-paper extraction accuracy."""
import hashlib
import json
from pathlib import Path
import re
import sys

import jsonschema
import pymupdf
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import prepare_dysphagia_batch as preparation
import batch_dual_extract as batch
import extraction_chapters as chapters
import participation_review as review

PAPER = 'PLE-0123456789abcdef'


def setup(tmp_path):
    snapshot = {'chapter': 'participation', 'captured_at': '2026-11-30T00:00:00Z',
                'decisions': [{'id': PAPER, 'stage': stage, 'decision': 'include', 'reviewer': 'human'}
                              for stage in ('title_abstract', 'full_text')]}
    pdf = tmp_path / (PAPER + '_Synthetic.pdf')
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((40, 60), 'Synthetic participation fixture. Participants described exclusion from conversations.')
        page.insert_text((40, 90), 'A participant said: I stopped attending the club. Authors identified social isolation.')
        doc.save(pdf)
    pdf.with_suffix('.source.json').write_text(json.dumps({'id': PAPER,
        'source': {'sha256': hashlib.sha256(pdf.read_bytes()).hexdigest(), 'licence': 'cc-by'}}))
    return snapshot, pdf


def test_chapter_identity_and_selection_do_not_leak_into_other_chapters(tmp_path):
    snapshot, _ = setup(tmp_path)
    out = tmp_path / 'manifest.json'
    result = preparation.prepare(snapshot, tmp_path, out, chapter='participation')
    assert batch.load_manifest(out)['papers'][0]['key'] == PAPER.replace('-', '_')
    assert result['chapter'] == 'participation'
    with pytest.raises(ValueError, match='Dysphagia screening snapshot'):
        preparation.validate_snapshot(snapshot)
    with pytest.raises(ValueError, match='requires the relationships'):
        batch.batch(out, tmp_path / 'run', ['one', 'two'], profile='analyses')
    snapshot['decisions'][1]['decision'] = 'unsure'
    assert not preparation.prepare(snapshot, tmp_path, tmp_path / 'held.json', chapter='participation')['papers']
    assert chapters.rules('aphasia') == ''
    assert 'participant quotations' in chapters.rules('participation').lower()
    assert 'white-out' not in chapters.rules('participation')


def test_source_contract_preserves_voice_and_rejects_unsupplied_evidence():
    sources = {'P1': {'source': {'text': 'I stopped attending the club.', 'page': 1}, 'classifications': {'A': 'current_result'}},
               'P2': {'source': {'text': 'Authors identified social isolation.', 'page': 1}, 'classifications': {'A': 'current_result'}}}
    entry = {'kind': 'qualitative_theme', 'finding_source_ids': ['P2'], **{f: [] for f in review.FIELDS}}
    entry['participant_quotation'] = ['P1']; entry['author_theme_or_interpretation'] = ['P2']
    data = {'entries': [entry], 'accounting': {'P1': 'unresolved', 'P2': 'represented'}}
    jsonschema.validate(data, review.schema(set(sources), set(sources)))
    entries, issues = review.materialize(data, sources, set(sources))
    assert entries[0]['source_evidence']['participant_quotation'][0]['text'] == sources['P1']['source']['text']
    assert entries[0]['source_evidence']['author_theme_or_interpretation'][0]['source_id'] == 'P2'
    assert 'measure_or_instrument' in entries[0]['missing_fields']
    assert issues and entries[0]['approved'] is False
    assert 'effect_size' not in entries[0] and 'p_value' not in entries[0]
    entry['respondent'] = ['invented']
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(data, review.schema(set(sources), set(sources)))
    with pytest.raises(ValueError, match='Unsupplied'):
        review.materialize(data, sources, set(sources))


def test_dual_extraction_to_participation_review_with_fake_models(tmp_path, monkeypatch):
    import relationship_evidence as evidence
    import review_dual_extract as reviewer
    from convert_relationship_review import load_review
    snapshot, pdf = setup(tmp_path)
    original = pdf.read_bytes()
    manifest = tmp_path / 'manifest.json'
    cohort = preparation.prepare(snapshot, tmp_path, manifest, chapter='participation')

    def infer(prompt, *args, **kwargs):
        assert 'post-stroke participation and lived-experience literature knowledge base' in prompt
        assert 'qualitative' in prompt and 'white-out' not in prompt
        return {'items': {sid: 'current_result' for sid in re.findall(r'\[([^;\n]+); PDF page', prompt)}}

    monkeypatch.setattr(evidence, 'infer_json', infer)
    monkeypatch.setattr(evidence, 'prepare_table_sources', lambda *a: [])
    monkeypatch.setattr(evidence, 'model_identity', lambda model: {'name': model, 'digest': 'digest-' + model})
    run = tmp_path / 'run'
    assert batch.batch(manifest, run, ['one', 'two'], execute=True, profile='relationships') == 0

    def fake_call(prompt, schema, directory, *args):
        directory.mkdir(parents=True)
        assert 'Do not impose an exposure/outcome pair' in prompt
        ids = list(schema['properties']['accounting']['properties'])
        entry = {'kind': 'qualitative_theme', 'finding_source_ids': ids, **{f: [] for f in review.FIELDS}}
        entry['author_theme_or_interpretation'] = ids
        result = {'entries': [entry], 'accounting': {sid: 'represented' for sid in ids}}
        jsonschema.validate(result, schema)
        return result

    monkeypatch.setattr(review, 'call', fake_call)
    monkeypatch.setattr(reviewer, 'identities', lambda host: {'third': 'digest-third'})
    out = tmp_path / 'review'; row = cohort['papers'][0]
    assert reviewer.review_one(run, row, out, 'third', 'http://localhost:11434', 20000,
                               {'third': 'digest-third'}) == 'requires_source_review'
    state = json.loads((out / 'status.json').read_text())
    assert state['chapter'] == 'participation' and not state['approved']
    text = (out / 'review.html').read_text()
    assert 'participant quotation' in text and 'Not located' in text
    assert set(re.findall(r'href="#([^"]+)"', text)) <= set(re.findall(r'id="([^"]+)"', text))
    assert all(review.digest(out / n) == h for n, h in state['output_hashes'].items())
    assert pdf.read_bytes() == original
    with pytest.raises(ValueError, match='Aphasia draft mapper'):
        load_review(out)
    with pytest.raises(ValueError, match='different weights'):
        review.review_one(run, row, tmp_path / 'bad-review', 'one', 'http://localhost:11434', 20000, {'one': 'digest-one'})
    (out / 'proposals.json').write_text('changed')
    with pytest.raises(ValueError, match='Previous review changed'):
        review.review_one(run, row, out, 'third', 'http://localhost:11434', 20000, {'third': 'digest-third'})
