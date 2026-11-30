import json
from pathlib import Path
import sys

import pymupdf
import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import prepare_aphasia_new as prep
import batch_dual_extract


def setup(tmp_path, keys=('New2026',)):
    repo = tmp_path / 'repo'; repo.mkdir()
    (repo / 'papers').mkdir(); (repo / 'screening').mkdir()
    (repo / 'logs').mkdir()
    history = tmp_path / 'history'; history.mkdir()
    records = []
    for i, key in enumerate(keys):
        records.append({'id': f'C{i:04d}', 'key': '@' + key, 'doi': f'10.1234/{key.lower()}',
                        'screening': [{'stage': s, 'decision': 'include', 'by': 'human'}
                                      for s in ('title_abstract', 'full_text')]})
        with pymupdf.open() as doc:
            page = doc.new_page(); page.insert_text((50, 60), f'{key} Synthetic main paper.')
            doc.save(repo / 'papers' / (key + '.pdf'))
    (repo / 'citations.md').write_text('\n'.join('## @' + key + '\nA synthetic citation.\n' for key in keys))
    (repo / 'screening/candidates.yaml').write_text(yaml.safe_dump({'candidates': records}))
    return repo, history, records


def previous(history, key, pdf, status='awaiting_independent_review', **extra):
    run = history / ('run-' + key); (run / key).mkdir(parents=True)
    (run / 'batch-config.json').write_text(json.dumps({'manifest': {'papers': [
        {'key': key, 'pdf_sha256': prep.sha(pdf), **extra}]}}))
    (run / key / 'status.json').write_text(json.dumps({'status': status}))


def test_only_new_papers_and_preview_does_not_count_as_processed(tmp_path):
    repo, history, _ = setup(tmp_path, ('Old2025', 'New2026'))
    previous(history, 'Old2025', repo / 'papers/Old2025.pdf')
    for name in ('first', 'second'):
        output = history / name / 'manifest.json'
        data = prep.prepare(repo, output, [history])
        assert [r['key'] for r in data['papers']] == ['New2026']
        assert data['skipped_existing'][0]['key'] == 'Old2025'
        assert batch_dual_extract.load_manifest(output)['chapter'] == 'aphasia'


@pytest.mark.parametrize('status', ['failed', 'interrupted', 'running', 'awaiting_independent_review'])
def test_existing_attempt_is_recovery_not_new(tmp_path, status):
    repo, history, _ = setup(tmp_path)
    previous(history, 'New2026', repo / 'papers/New2026.pdf', status)
    data = prep.prepare(repo, tmp_path / 'out.json', [history])
    assert not data['papers']
    assert status in str(data['skipped_existing'][0]['evidence'])


def test_changed_pdf_same_paper_and_renamed_key_with_same_doi_are_not_new(tmp_path):
    repo, history, _ = setup(tmp_path)
    previous(history, 'FormerKey', repo / 'papers/New2026.pdf', doi='https://doi.org/10.1234/new2026')
    (repo / 'papers/New2026.pdf').write_bytes(b'changed source is not an automatic re-extraction')
    data = prep.prepare(repo, tmp_path / 'out.json', [history])
    assert not data['papers'] and data['skipped_existing']


def test_retired_and_annotated_legacy_work_stays_out(tmp_path):
    repo, history, _ = setup(tmp_path, ('Retired2025', 'Annotated2025', 'New2026'))
    (repo / 'logs/baseline').mkdir()
    (repo / 'logs/baseline/2026-11-12.json').write_text(json.dumps({'retired_drafts': [{'citations': ['@Retired2025']}]}))
    (repo / 'papers/C0001_Annotated2025_annotated.pdf').write_bytes(b'legacy')
    data = prep.prepare(repo, tmp_path / 'out.json', [history])
    assert [r['key'] for r in data['papers']] == ['New2026']


def test_ta_only_and_current_unsure_are_not_eligible(tmp_path):
    _, _, rows = setup(tmp_path)
    row = rows[0]
    assert prep.eligible(row)
    row['screening'].append({'stage': 'full_text', 'decision': 'unsure', 'by': 'other'})
    assert not prep.eligible(row)
    row['screening'] = row['screening'][:1]
    assert not prep.eligible(row)


def test_reopened_screening_uses_latest_applied_decision_not_historical_aliases(tmp_path):
    _, _, rows = setup(tmp_path)
    row = rows[0]
    row['screening'] = [
        {'stage': 'title_abstract', 'decision': 'exclude', 'by': 'reviewer-name'},
        {'stage': 'title_abstract', 'decision': 'include', 'by': 'account-alias'},
        {'stage': 'full_text', 'decision': 'unsure', 'by': 'account-alias'},
        {'stage': 'full_text', 'decision': 'include', 'by': 'reviewer-name'},
    ]
    assert prep.eligible(row)
    row['screening'].append({'stage': 'full_text', 'decision': 'exclude', 'by': 'reviewer-name'})
    assert not prep.eligible(row)


def test_unavailable_history_and_overwrite_refused(tmp_path):
    repo, history, _ = setup(tmp_path)
    with pytest.raises(ValueError, match='History folder is unavailable'):
        prep.prepare(repo, tmp_path / 'out.json', [tmp_path / 'missing'])
    output = tmp_path / 'out.json'; output.write_text('preserve')
    with pytest.raises(ValueError, match='Manifest already exists'):
        prep.prepare(repo, output, [history])
    assert output.read_text() == 'preserve'


def test_unapplied_screening_change_is_held(tmp_path):
    repo, history, _ = setup(tmp_path)
    inbox = repo / 'logs/portal/inbox'; inbox.mkdir(parents=True)
    (inbox / 'decision.json').write_text(json.dumps({'id': 'C0000', 'kind': 'screen'}))
    data = prep.prepare(repo, tmp_path / 'out.json', [history])
    assert not data['papers'] and 'Unapplied' in data['pending'][0]['reason']
