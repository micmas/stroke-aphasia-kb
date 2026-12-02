"""Batch selection and safe review delegation, without running any models."""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import run_dysphagia_review as launcher
sys.path.insert(0, str(launcher.ROOT))
import kb


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def make_batch(folder, chapter='dysphagia', complete=True):
    write(folder / 'extraction/batch-config.json', {
        'profile': 'relationships', 'manifest': {'chapter': chapter,
            'papers': [{'key': 'DYS_test', 'chapter': chapter}]}})
    if complete:
        write(folder / 'extraction/DYS_test/status.json', {'status': 'awaiting_independent_review'})
    return folder


@pytest.fixture(autouse=True)
def idle(monkeypatch):
    monkeypatch.setattr(kb, 'active_jobs', lambda: [])


def test_latest_is_launch_time_not_recent_touch_or_last_completed(tmp_path):
    newest = make_batch(tmp_path / 'dysphagia-batch-20261130-125318', complete=False)
    older = make_batch(tmp_path / 'dysphagia-batch-20261129-120000-abc')
    older.touch()
    assert launcher.latest_batch(tmp_path) == newest
    with pytest.raises(ValueError, match='unfinished'):
        launcher.ready_papers(newest)


def test_no_batch_and_ambiguous_timestamp_need_explicit_selection(tmp_path):
    with pytest.raises(ValueError, match='No Dysphagia batch'):
        launcher.latest_batch(tmp_path)
    for suffix in ('abc', 'def'):
        make_batch(tmp_path / f'dysphagia-batch-20261130-125318-{suffix}')
    with pytest.raises(ValueError, match='Several batches'):
        launcher.latest_batch(tmp_path)


@pytest.mark.parametrize('chapter', ['aphasia', 'participation', None])
def test_other_chapters_cannot_be_reviewed(tmp_path, chapter):
    make_batch(tmp_path, chapter=chapter)
    with pytest.raises(ValueError, match='not a Dysphagia'):
        launcher.review_batch(tmp_path, run=lambda _: pytest.fail('Must not start'))


def test_active_extraction_stops_before_reading_or_writing(tmp_path, monkeypatch):
    monkeypatch.setattr(kb, 'active_jobs', lambda: ['running extraction'])
    with pytest.raises(ValueError, match='still running'):
        launcher.review_batch(tmp_path, run=lambda _: pytest.fail('Must not start'))
    assert list(tmp_path.iterdir()) == []


def test_preview_is_read_only(tmp_path):
    make_batch(tmp_path)
    assert launcher.review_batch(tmp_path, check=True, run=lambda _: pytest.fail('No inference')) == 0
    assert not (tmp_path / 'review').exists()


def test_review_uses_saved_extraction_and_default_reviewer_with_spaces(tmp_path):
    folder = make_batch(tmp_path / 'batch with spaces')
    calls = []
    def run(args):
        calls.append(list(map(str, args)))
        write(launcher.review_output(folder) / 'batch-status.json', {'papers': [
            {'paper': 'DYS_test', 'status': 'requires_revision'}], 'skipped': []})
        html = launcher.review_output(folder) / 'DYS_test/review.html'
        html.parent.mkdir(exist_ok=True)
        html.write_text('Human review needed')
        return 1
    assert launcher.review_batch(folder, run=run) == 0
    assert calls[0][3] == 'review'
    assert 'extract' not in calls[0]
    assert str(folder / 'extraction') in calls[0]
    assert calls[0][-3:] == ['--model', 'gemma4:26b', '--run']
    # Repeated use delegates to the same destination, letting existing hash checks
    # reuse completed packets rather than starting a separate batch.
    assert launcher.review_batch(folder, run=run) == 0
    assert calls[0] == calls[1]


@pytest.mark.parametrize('status', ['failed', 'interrupted'])
def test_failure_is_not_reported_as_completed(tmp_path, status):
    make_batch(tmp_path)
    def run(_):
        write(launcher.review_output(tmp_path) / 'batch-status.json', {'papers': [
            {'paper': 'DYS_test', 'status': status}], 'skipped': []})
        return 1
    with pytest.raises(RuntimeError, match='failed or are missing'):
        launcher.review_batch(tmp_path, run=run)


def test_old_success_report_cannot_hide_a_new_startup_failure(tmp_path):
    make_batch(tmp_path)
    write(launcher.review_output(tmp_path) / 'batch-status.json', {'papers': [
        {'paper': 'DYS_test', 'status': 'requires_source_review'}], 'skipped': []})
    with pytest.raises(RuntimeError, match='Review stopped'):
        launcher.review_batch(tmp_path, run=lambda _: 1)


def test_changed_review_version_preserves_old_outputs(tmp_path):
    make_batch(tmp_path)
    old = tmp_path / 'review/DYS_test/status.json'
    write(old, {'binding': {'code': {}}, 'status': 'requires_revision'})
    before = old.read_bytes()
    output = launcher.review_output(tmp_path)
    assert output.name.startswith('review-quality-')
    assert output == launcher.review_output(tmp_path)
    assert not output.exists() and old.read_bytes() == before
    assert launcher.review_output(tmp_path, fresh=True) != output
    assert launcher.review_output(tmp_path, fresh=True) != launcher.review_output(tmp_path, fresh=True)
