"""Recoverable, serialized promotion writes. Journals survive process interruption."""
import hashlib
import json
from pathlib import Path
from pipeline_files import atomic_write, BUCKETS


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def model_transaction(record):
    return 'MODEL-APPROVED' in record.get('line', '') or 'reviewer: model:' in record.get('line', '').lower()


def paused_model(root, record):
    if not model_transaction(record):
        return False
    from automatic_approval import require_enabled
    try:
        require_enabled(root)
    except ValueError:
        return True
    return False


def check_pending_overlap(root, draft, canonical):
    """Never let a new operation overwrite an isolated pending transaction."""
    for journal in sorted((root / 'logs/promotion_transactions').glob('*.json')):
        record = json.loads(journal.read_text())
        if record['done']:
            continue
        if (root / record['draft']).resolve() == draft.resolve() or (root / record['canonical']).resolve() == canonical.resolve():
            raise ValueError('Overlapping pending promotion; manual recovery required: ' + journal.name)


def recover(root, journal):
    record = json.loads(journal.read_text())
    if record['done']:
        return
    if 'MODEL-APPROVED' in record.get('line', '') or 'reviewer: model:' in record.get('line', '').lower():
        from automatic_approval import require_enabled
        require_enabled(root)
    draft, canonical, log = (root / record[k] for k in ('draft', 'canonical', 'log'))
    # A journal must never be a route outside this repository.
    for path in (draft, canonical, log):
        path.resolve().relative_to(root.resolve())
    if draft.relative_to(root).parts[:1] != ('drafts',) or canonical.relative_to(root).parts[0] not in BUCKETS:
        raise ValueError('Invalid promotion journal destination')
    if digest(draft) not in (record['draft_sha'], None):
        raise ValueError('Draft changed during pending promotion; preserve it for manual recovery')
    current = digest(canonical)
    if current not in (record['before'], record['after']):
        raise ValueError('Canonical changed during pending promotion; manual recovery required')
    if current != record['after']:
        atomic_write(canonical, record['text'])
    old_log = log.read_text() if log.exists() else ''
    marker = f" | operation: {journal.stem}"
    if marker not in old_log:
        atomic_write(log, old_log + record['line'].rstrip('\n') + marker + '\n')
    if draft.exists():
        draft.unlink()
    record['done'] = True
    record.pop('text')
    atomic_write(journal, json.dumps(record, indent=2) + '\n')


def commit(root, draft, canonical, text, log, line, record_ids=()):
    check_pending_overlap(root, draft, canonical)
    original = digest(draft)
    operation = hashlib.sha256((str(draft.relative_to(root)) + ':' + original).encode()).hexdigest()
    journal = root / 'logs/promotion_transactions' / (operation + '.json')
    record = dict(draft=str(draft.relative_to(root)), canonical=str(canonical.relative_to(root)),
                  log=str(log.relative_to(root)), draft_sha=original, before=digest(canonical),
                  after=hashlib.sha256(text.encode()).hexdigest(), text=text, line=line,
                  record_ids=list(record_ids), done=False)
    if journal.exists():
        saved = json.loads(journal.read_text())
        if saved['done']:
            raise ValueError('This exact draft was already promoted; refusing duplicate evidence')
    else:
        atomic_write(journal, json.dumps(record, indent=2) + '\n')
    recover(root, journal)


def recover_pending(root, draft):
    resumed = False
    for journal in sorted((root / 'logs/promotion_transactions').glob('*.json')):
        record = json.loads(journal.read_text())
        if not record['done']:
            if paused_model(root, record):
                if (root / record['draft']).resolve() == draft.resolve():
                    raise ValueError('Automatic approval paused: this draft has a pending model transaction')
                continue  # retained, not replayed; commit checks canonical overlap
            recover(root, journal)
            resumed |= record['draft'] == str(draft.relative_to(root))
    return resumed
