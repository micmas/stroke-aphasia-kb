"""Launcher boundaries: never start models on preparation failure or hide failed review."""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import run_dysphagia_batch as launcher


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def fake_pipeline(folder, *, review_status='requires_revision', missing_html=False, skipped=False):
    calls = []

    def run(args):
        args = list(map(str, args))
        calls.append(args)
        if args[0].endswith('prepare-dysphagia.command'):
            write(folder / 'manifest.json', {'papers': [{'key': 'DYS_test'}]})
            return 0
        if 'extract' in args:
            return 0
        write(folder / 'review/batch-status.json', {
            'papers': [{'paper': 'DYS_test', 'status': review_status}],
            'skipped': [{'key': 'DYS_other'}] if skipped else []})
        if not missing_html:
            (folder / 'review/DYS_test').mkdir()
            (folder / 'review/DYS_test/review.html').write_text('Review required')
        return 1  # Normal for saved packets requiring revision, also for real failure.

    return calls, run


def test_revision_is_a_saved_packet_not_a_processing_failure(tmp_path, capsys):
    folder = tmp_path / 'batch with spaces'
    calls, run = fake_pipeline(folder)
    assert launcher.run_batch(folder, limit=2, run=run) == 0
    assert len(calls) == 3
    assert calls[0][-2:] == ['--limit', '2']
    assert str(folder / 'manifest.json') in calls[1]
    assert '--run' in calls[1] and '--run' in calls[2]
    assert 'Nothing approved or published' in capsys.readouterr().out


@pytest.mark.parametrize('options', [
    {'review_status': 'failed'}, {'missing_html': True}, {'skipped': True}])
def test_failure_or_missing_packet_is_not_reported_as_finished(tmp_path, options):
    _, run = fake_pipeline(tmp_path, **options)
    with pytest.raises(RuntimeError, match='failed or are missing'):
        launcher.run_batch(tmp_path, run=run)


def test_failed_preparation_never_starts_extraction(tmp_path):
    calls = []

    def run(args):
        calls.append(args)
        return 1

    with pytest.raises(RuntimeError, match='no extraction started'):
        launcher.run_batch(tmp_path, run=run)
    assert len(calls) == 1


def test_no_ready_papers_is_a_clear_noop(tmp_path, capsys):
    calls = []

    def run(args):
        calls.append(args)
        write(tmp_path / 'manifest.json', {'papers': [], 'pending': [{'id': 'DYS_missing'}]})
        return 1

    assert launcher.run_batch(tmp_path, run=run) == 0
    assert len(calls) == 1
    assert 'No ready papers' in capsys.readouterr().out


def test_extraction_failure_stops_before_review(tmp_path):
    calls, normal = fake_pipeline(tmp_path)

    def run(args):
        rc = normal(args)
        return 1 if 'extract' in args else rc

    with pytest.raises(RuntimeError, match='review has not started'):
        launcher.run_batch(tmp_path, run=run)
    assert len(calls) == 2


def test_existing_job_blocks_launcher_before_ollama_or_files(tmp_path, monkeypatch):
    sys.path.insert(0, str(launcher.ROOT))
    import kb
    monkeypatch.setattr(kb, 'active_jobs', lambda: ['existing extraction'])
    monkeypatch.setattr(launcher.urllib.request, 'urlopen', lambda *a, **k: pytest.fail('No Ollama access while busy'))
    with pytest.raises(RuntimeError, match='Let it finish'):
        launcher.preflight()


@pytest.mark.parametrize('mode', ['ready', 'missing', 'same_weights'])
def test_model_preflight_checks_installed_distinct_weights(monkeypatch, mode):
    import io
    sys.path.insert(0, str(launcher.ROOT))
    import kb
    monkeypatch.setattr(kb, 'active_jobs', lambda: [])
    models = [{'name': name, 'digest': str(i)} for i, name in enumerate(launcher.MODELS)]
    if mode == 'missing':
        models.pop()
    if mode == 'same_weights':
        models[-1]['digest'] = models[0]['digest']
    monkeypatch.setattr(launcher.urllib.request, 'urlopen',
                        lambda *a, **k: io.BytesIO(json.dumps({'models': models}).encode()))
    if mode == 'ready':
        launcher.preflight()
    else:
        with pytest.raises(RuntimeError, match='Install these' if mode == 'missing' else 'different model weights'):
            launcher.preflight()
