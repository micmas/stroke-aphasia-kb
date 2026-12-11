"""Governed migration transactions are exercised only in temporary repositories."""
import copy
import fcntl
import json
from pathlib import Path

import pytest
import yaml
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import canonical_migration as cm
import canonical_migration_apply as tx

REPO = Path(__file__).resolve().parents[1]
NAMES = ('word_class_comprehension', 'noun_verb_comprehension_accuracy')


def batch(root):
    proposals = []
    for name in NAMES:
        target = root / 'regions' / (name + '.md')
        target.parent.mkdir(parents=True, exist_ok=True)
        fixture = REPO / 'regions' / (name + '.md')
        if not fixture.exists():
            fixture = REPO / 'impairments' / (name + '.md')
        fm, body = cm.parse_markdown(fixture)
        target.write_text(cm.serialize(dict(fm, kind='network'), body))
    for name in NAMES:
        proposals.append(cm.plan(root, dict(source=f'regions/{name}.md',
            destination=f'impairments/{name}.md', kind='impairment', finding_ids={'f1': 'f1'},
            reason='Test organizational move; no new scientific approval')))
    auth = dict(purpose='organizational_migration', scientific_approval=False, confirmed=True,
                authorized_by='test:user', decision_reference='test:explicit-moves',
                plan_sha256s=sorted(p['plan_sha256'] for p in proposals))
    review = dict(approved=True, reviewed_by='test:independent', review_reference='test:review',
                  tool_sha256s=tx.tool_hashes())
    return proposals, auth, review


def snapshot(root):
    return {str(p.relative_to(root)): p.read_bytes() for bucket in cm.BUCKETS
            for p in (root / bucket).glob('*.md')} | {
        cm.REGISTRY: (root / cm.REGISTRY).read_bytes() if (root / cm.REGISTRY).exists() else None}


def test_batch_moves_preserve_science_and_review_merge_all_aliases(tmp_path):
    proposals, auth, review = batch(tmp_path)
    journal = tx.apply(tmp_path, proposals, auth, review)
    record = json.loads(journal.read_text())
    assert record['status'] == 'applied'
    assert record['payload']['authorization'] == auth
    assert record['payload']['scientific_approval'] is False
    assert record['payload']['proposals'] == proposals
    aliases = json.loads((tmp_path / cm.REGISTRY).read_text())
    assert len(aliases['findings']) == 4
    for p in proposals:
        assert not (tmp_path / p['spec']['source']).exists()
        fm, _ = cm.parse_markdown(tmp_path / p['spec']['destination'])
        before = yaml.safe_load(p['changes'][-1]['before'].split('---', 2)[1])
        assert fm == dict(before, kind='impairment')
        assert aliases['findings'][p['spec']['source']+'/f1'] == p['spec']['destination']+'/f1'
    with pytest.raises(ValueError):
        tx.apply(tmp_path, proposals, auth, review)


@pytest.mark.parametrize('field,value', [('confirmed', False), ('scientific_approval', True),
    ('plan_sha256s', []), ('authorized_by', ''), ('decision_reference', ''), ('purpose', 'approval')])
def test_authorization_is_exact_and_never_scientific_approval(tmp_path, field, value):
    p, auth, review = batch(tmp_path); before = snapshot(tmp_path)
    auth[field] = value
    with pytest.raises(ValueError, match='authorization'):
        tx.apply(tmp_path, p, auth, review)
    assert snapshot(tmp_path) == before


def test_missing_or_stale_tool_review_is_rejected(tmp_path):
    p, auth, review = batch(tmp_path)
    for r in [{}, dict(review, approved=False), dict(review, tool_sha256s={})]:
        with pytest.raises(ValueError, match='technical review'):
            tx.apply(tmp_path, p, auth, r)


def test_stale_plan_and_pending_promotion_block_batch(tmp_path):
    p, auth, review = batch(tmp_path)
    source = tmp_path / p[0]['spec']['source']; source.write_text(source.read_text()+'\nConcurrent note.\n')
    before = snapshot(tmp_path)
    with pytest.raises(ValueError, match='changed'):
        tx.apply(tmp_path, p, auth, review)
    assert snapshot(tmp_path) == before
    source.write_text(p[0]['changes'][-1]['before'])
    pending = tmp_path / 'logs/promotion_transactions/old.json'; pending.parent.mkdir(parents=True)
    pending.write_text('{"done":false}')
    with pytest.raises(ValueError, match='Pending transaction'):
        tx.apply(tmp_path, p, auth, review)


@pytest.mark.parametrize('fail_at', [1, 2, 3, 4, 5])
def test_write_failure_rolls_back_whole_batch(tmp_path, monkeypatch, fail_at):
    p, auth, review = batch(tmp_path); before = snapshot(tmp_path)
    original = tx.write_state; count = 0
    def fail_once(path, text):
        nonlocal count
        count += 1
        if count == fail_at:
            raise OSError('injected failure')
        original(path, text)
    monkeypatch.setattr(tx, 'write_state', fail_once)
    with pytest.raises(OSError, match='injected'):
        tx.apply(tmp_path, p, auth, review)
    assert snapshot(tmp_path) == before
    records = list((tmp_path / tx.TRANSACTIONS).glob('*.json'))
    assert len(records) == 1 and json.loads(records[0].read_text())['status'] == 'rolled_back'


def test_crash_is_explicitly_recoverable_and_does_not_overwrite_concurrent_work(tmp_path, monkeypatch):
    p, auth, review = batch(tmp_path); before = snapshot(tmp_path)
    original = tx.write_state; count = 0
    def crash(path, text):
        nonlocal count
        count += 1
        if count == 2:
            raise KeyboardInterrupt('simulated crash')
        original(path, text)
    monkeypatch.setattr(tx, 'write_state', crash)
    with pytest.raises(KeyboardInterrupt):
        tx.apply(tmp_path, p, auth, review)
    monkeypatch.setattr(tx, 'write_state', original)
    journal, = (tmp_path / tx.TRANSACTIONS).glob('*.json')
    with pytest.raises(ValueError, match='Pending transaction'):
        tx.apply(tmp_path, p, auth, review)
    changed = tmp_path / p[0]['spec']['source']
    saved = changed.read_bytes(); changed.write_text('Concurrent work')
    with pytest.raises(ValueError, match='Concurrent change'):
        tx.rollback(tmp_path, journal.stem)
    assert changed.read_text() == 'Concurrent work'
    changed.write_bytes(saved)
    tx.rollback(tmp_path, journal.stem)
    assert snapshot(tmp_path) == before
    assert json.loads(journal.read_text())['status'] == 'rolled_back'


def test_lock_and_symlink_boundaries(tmp_path):
    p, auth, review = batch(tmp_path)
    with (tmp_path / '.promotion.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(BlockingIOError):
            tx.apply(tmp_path, p, auth, review)
    outside = tmp_path / 'outside'; outside.mkdir()
    (tmp_path / 'logs').symlink_to(outside, target_is_directory=True)
    before = snapshot(tmp_path)
    with pytest.raises(ValueError, match='symlink'):
        tx.apply(tmp_path, p, auth, review)
    assert snapshot(tmp_path) == before
    assert not list(outside.iterdir())


def test_overlaps_and_unresolved_plan_obligations_fail(tmp_path):
    p, _, _ = batch(tmp_path)
    with pytest.raises(ValueError, match='Overlapping'):
        tx.changes_for([p[0], p[0]])
    for key in ['validation_issues', 'incoming_target_references']:
        bad = copy.deepcopy(p[0]); bad[key] = ['unresolved']
        with pytest.raises(ValueError, match='Unresolved'):
            tx.changes_for([bad])


def test_final_journal_failure_restores_original_records(tmp_path, monkeypatch):
    p, auth, review = batch(tmp_path); before = snapshot(tmp_path)
    original = tx.atomic_write
    def fail_completion(path, text):
        if path.parent.name == 'transactions' and '"status": "applied"' in text:
            raise OSError('journal completion failure')
        original(path, text)
    monkeypatch.setattr(tx, 'atomic_write', fail_completion)
    with pytest.raises(OSError, match='completion'):
        tx.apply(tmp_path, p, auth, review)
    assert snapshot(tmp_path) == before
    journal, = (tmp_path / tx.TRANSACTIONS).glob('*.json')
    assert json.loads(journal.read_text())['status'] == 'rolled_back'


def test_recovery_rejects_edited_journal_before_touching_files(tmp_path, monkeypatch):
    p, auth, review = batch(tmp_path); before = snapshot(tmp_path)
    def crash(path, text):
        raise KeyboardInterrupt()
    monkeypatch.setattr(tx, 'write_state', crash)
    with pytest.raises(KeyboardInterrupt):
        tx.apply(tmp_path, p, auth, review)
    journal, = (tmp_path / tx.TRANSACTIONS).glob('*.json')
    record = json.loads(journal.read_text())
    record['payload']['changes'][0]['after'] = 'corrupt'
    journal.write_text(json.dumps(record))
    with pytest.raises(ValueError, match='digest'):
        tx.rollback(tmp_path, journal.stem)
    assert snapshot(tmp_path) == before


def authorize(proposals):
    return dict(purpose='organizational_migration', scientific_approval=False,
                confirmed=True, authorized_by='test:user', decision_reference='test:decision',
                plan_sha256s=sorted(p['plan_sha256'] for p in proposals))


def test_combined_destinations_cannot_create_duplicate_global_entity_ids(tmp_path, monkeypatch):
    original, _, review = batch(tmp_path)
    proposals = [cm.plan(tmp_path, dict(p['spec'], destination=f'{bucket}/shared.md', kind=kind))
                 for p, bucket, kind in zip(original, ['impairments', 'regions'], ['impairment', 'network'])]
    before = snapshot(tmp_path)
    def no_write(*args):
        pytest.fail('Duplicate namespace must fail before journal or canonical writes')
    monkeypatch.setattr(tx, 'atomic_write', no_write)
    monkeypatch.setattr(tx, 'write_state', no_write)
    with pytest.raises(ValueError, match='Duplicate canonical entity ID'):
        tx.apply(tmp_path, proposals, authorize(proposals), review)
    assert snapshot(tmp_path) == before
    assert not (tmp_path / tx.TRANSACTIONS).exists()


def test_unaffected_namespace_duplicates_also_block_before_writes(tmp_path, monkeypatch):
    original, _, review = batch(tmp_path)
    fm, body = cm.parse_markdown(tmp_path / original[0]['spec']['source'])
    for bucket in ['regions', 'impairments']:
        path = tmp_path / bucket / 'unaffected.md'; path.parent.mkdir(exist_ok=True)
        path.write_text(cm.serialize(dict(fm, id='unaffected'), body))
    proposals = [cm.plan(tmp_path, p['spec']) for p in original]
    before = snapshot(tmp_path)
    def no_write(*args):
        pytest.fail('Unaffected duplicate must fail before journal or canonical writes')
    monkeypatch.setattr(tx, 'atomic_write', no_write)
    with pytest.raises(ValueError, match='Duplicate canonical entity ID'):
        tx.apply(tmp_path, proposals, authorize(proposals), review)
    assert snapshot(tmp_path) == before
    assert not (tmp_path / tx.TRANSACTIONS).exists()


def test_existing_destination_consolidation_validates_final_namespace(tmp_path):
    original, _, review = batch(tmp_path)
    source, destination = [p['spec']['source'] for p in original]
    before_source, _ = cm.parse_markdown(tmp_path / source)
    before_destination, _ = cm.parse_markdown(tmp_path / destination)
    proposal = cm.plan(tmp_path, dict(source=source, destination=destination,
        kind='network', finding_ids={'f1': 'f2'}, reason='Explicit test consolidation'))
    tx.apply(tmp_path, [proposal], authorize([proposal]), review)
    actual, _ = cm.parse_markdown(tmp_path / destination)
    assert actual['findings'] == before_destination['findings'] + [dict(before_source['findings'][0], id='f2')]
    assert not (tmp_path / source).exists()
