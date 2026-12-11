"""Apply reviewed organizational migration plans as a recoverable locked batch.

This does not approve scientific findings or resume automatic approval. Apply
requires user authorization bound to the plan hashes and a separate technical
review receipt bound to the tool bytes. A crash leaves a journal for explicit
rollback; no pending transaction is silently replayed.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
from pathlib import Path

import yaml

import canonical_migration as cm
from pipeline_files import atomic_write

TRANSACTIONS = 'logs/canonical_migrations/transactions'
TOOL_FILES = ('canonical_migration.py', 'canonical_migration_apply.py', 'pipeline_files.py')


def tool_hashes():
    return {name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
            for name in TOOL_FILES}


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2) + '\n'


def safe_path(root, relative):
    path = root / relative
    path.resolve().relative_to(root.resolve())
    if any(p.is_symlink() for p in (path, *path.parents) if p != root.parent):
        raise ValueError('Migration paths must not use symlinks')
    return path


def contents(path):
    return path.read_text(encoding='utf-8') if path.exists() else None


def write_state(path, text):
    if text is not None:
        atomic_write(path, text)
    elif path.exists():
        path.unlink()
        fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def changes_for(proposals):
    """Merge only registry changes; overlapping canonical writes are refused."""
    changes = {}; registry = None; before_registry = None
    for proposal in proposals:
        if proposal.get('validation_issues') or proposal.get('incoming_target_references'):
            raise ValueError('Unresolved validation issues or incoming target references')
        for change in proposal['changes']:
            relative = change['path']
            if relative == cm.REGISTRY:
                if registry is None:
                    before_registry = change['before']
                    registry = json.loads(before_registry) if before_registry else {'entries': {}, 'findings': {}}
                if change['before'] != before_registry:
                    raise ValueError('Plans do not share the same permalink registry')
                for kind, aliases in json.loads(change['after']).items():
                    for old, new in aliases.items():
                        cm._alias(registry[kind], old, new)
            else:
                # Revalidate paths on recovery as well as planning.
                if Path(relative).is_absolute() or len(Path(relative).parts) != 2:
                    raise ValueError('Invalid canonical change path')
                if relative in changes:
                    raise ValueError('Overlapping canonical changes')
                changes[relative] = {k: change[k] for k in ('path', 'before', 'after')}
    if registry is None:
        raise ValueError('No migration plans')
    changes[cm.REGISTRY] = dict(path=cm.REGISTRY, before=before_registry,
                               after=json.dumps(registry, indent=2, sort_keys=True) + '\n')
    # Write new records and aliases before removing old paths. Readers without
    # the promotion lock can see this short transitional state; no publication
    # should run until the transaction completes.
    return sorted(changes.values(), key=lambda c: (c['after'] is None, c['path']))


def validate_namespace(root, changes):
    """Check the final global entry namespace, including untouched records.

    Apply replacements/removals in memory first: an intentional consolidation
    occupies its existing destination once, and a bucket move removes its old
    path. Distinct paths alone do not guarantee distinct exported entry IDs.
    """
    proposed = {str(path.relative_to(root)): contents(safe_path(root, str(path.relative_to(root))))
                for bucket in cm.BUCKETS for path in sorted((root / bucket).glob('*.md'))}
    for change in changes:
        if change['path'] == cm.REGISTRY:
            continue
        if change['after'] is None:
            proposed.pop(change['path'], None)
        else:
            proposed[change['path']] = change['after']
    ids = {}
    for relative, text in sorted(proposed.items()):
        parts = text.split('---', 2)
        if len(parts) != 3 or parts[0].strip():
            raise ValueError('Invalid canonical frontmatter: ' + relative)
        fm = yaml.safe_load(parts[1])
        entry_id = fm.get('id') if isinstance(fm, dict) else None
        if not isinstance(entry_id, str) or not entry_id.strip():
            raise ValueError('Missing canonical entity ID: ' + relative)
        if entry_id in ids:
            raise ValueError(f'Duplicate canonical entity ID {entry_id}: {ids[entry_id]}, {relative}')
        ids[entry_id] = relative


def validate_receipts(proposals, authorization, review):
    hashes = sorted(p['plan_sha256'] for p in proposals)
    if (len(set(hashes)) != len(hashes) or authorization.get('plan_sha256s') != hashes
            or authorization.get('confirmed') is not True
            or authorization.get('purpose') != 'organizational_migration'
            or authorization.get('scientific_approval') is not False
            or not str(authorization.get('authorized_by') or '').strip()
            or not str(authorization.get('decision_reference') or '').strip()):
        raise ValueError('Explicit organizational authorization must bind exactly these plans')
    if (review.get('approved') is not True or review.get('tool_sha256s') != tool_hashes()
            or not str(review.get('reviewed_by') or '').strip()
            or not str(review.get('review_reference') or '').strip()):
        raise ValueError('Independent technical review must bind current tool bytes')


def check_no_pending(root):
    for folder in (TRANSACTIONS, 'logs/promotion_transactions'):
        for path in sorted((root / folder).glob('*.json')):
            record = json.loads(path.read_text())
            pending = record.get('status') == 'pending' if folder == TRANSACTIONS else not record.get('done')
            if pending:
                raise ValueError('Pending transaction requires explicit recovery: ' + str(path))


def rollback_changes(root, changes):
    # Check ALL destinations before touching any: preserve unexpected concurrent
    # work and retain the pending journal for manual reconciliation.
    for change in changes:
        path = safe_path(root, change['path'])
        if contents(path) not in (change['before'], change['after']):
            raise ValueError('Concurrent change; manual recovery required: ' + change['path'])
    for change in reversed(changes):
        path = safe_path(root, change['path'])
        if contents(path) == change['after']:
            write_state(path, change['before'])


def apply(root, proposals, authorization, review):
    root = Path(root).resolve()
    validate_receipts(proposals, authorization, review)
    with safe_path(root, '.promotion.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        check_no_pending(root)
        for proposal in proposals:
            try:
                cm.check_current(root, proposal)
            except FileNotFoundError as exc:
                raise ValueError('Canonical source disappeared; plan is no longer current') from exc
        changes = changes_for(proposals)
        for change in changes:
            path = safe_path(root, change['path'])
            if change['path'] != cm.REGISTRY:
                cm.canonical_path(root, change['path'])
            if contents(path) != change['before']:
                raise ValueError('Migration destination changed')
        validate_namespace(root, changes)
        payload = dict(proposals=proposals, authorization=authorization, technical_review=review,
                       changes=changes, scientific_approval=False)
        operation = cm.sha(encode(payload))
        journal = safe_path(root, TRANSACTIONS + '/' + operation + '.json')
        if journal.exists():
            raise ValueError('Transaction already recorded; inspect its outcome')
        record = dict(operation=operation, payload=payload, status='pending')
        atomic_write(journal, encode(record))
        try:
            for change in changes:
                path = safe_path(root, change['path'])
                if contents(path) != change['before']:
                    raise ValueError('Concurrent change; aborting: ' + change['path'])
                write_state(path, change['after'])
            for change in changes:
                if contents(safe_path(root, change['path'])) != change['after']:
                    raise ValueError('Post-write verification failed')
            record['status'] = 'applied'
            atomic_write(journal, encode(record))
        except Exception:
            rollback_changes(root, changes)
            record['status'] = 'rolled_back'
            atomic_write(journal, encode(record))
            raise
        return journal


def rollback(root, operation):
    root = Path(root).resolve()
    if not isinstance(operation, str) or not re.fullmatch('[0-9a-f]{64}', operation):
        raise ValueError('Expected transaction hash')
    with safe_path(root, '.promotion.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        journal = safe_path(root, TRANSACTIONS + '/' + operation + '.json')
        record = json.loads(journal.read_text()); payload = record['payload']
        if record.get('operation') != operation or cm.sha(encode(payload)) != operation:
            raise ValueError('Transaction digest mismatch')
        if record['status'] != 'pending':
            raise ValueError('Only interrupted pending transactions can be rolled back')
        changes = changes_for(payload['proposals'])
        if changes != payload['changes']:
            raise ValueError('Transaction changes differ from proposals')
        for change in changes:
            if change['path'] != cm.REGISTRY:
                cm.canonical_path(root, change['path'])
        rollback_changes(root, changes)
        record['status'] = 'rolled_back'
        atomic_write(journal, encode(record))
        return journal


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('--root', type=Path, default=cm.ROOT)
    parser.add_argument('--plan', action='append', type=Path)
    parser.add_argument('--authorization', type=Path)
    parser.add_argument('--technical-review', type=Path)
    parser.add_argument('--rollback', metavar='TRANSACTION_HASH')
    parser.add_argument('--tool-hashes', action='store_true')
    args = parser.parse_args()
    if args.tool_hashes:
        print(encode(tool_hashes())); return
    if args.rollback:
        if args.plan or args.authorization or args.technical_review:
            parser.error('Rollback cannot be combined with application inputs')
        print(rollback(args.root, args.rollback)); return
    if not args.plan or not args.authorization or not args.technical_review:
        parser.error('--plan, --authorization and --technical-review are required')
    print(apply(args.root, [json.loads(p.read_text()) for p in args.plan],
                json.loads(args.authorization.read_text()), json.loads(args.technical_review.read_text())))


if __name__ == '__main__':
    main()
