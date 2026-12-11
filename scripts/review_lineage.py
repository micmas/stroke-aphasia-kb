"""Byte lineage for portal metadata writes; never a scientific approval.

Only metadata changes and human mark resolutions preserve source-review identity.
The sidecar is outside the draft, so recording an after hash is not self-referential.
"""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
from review_binding import review_content, review_digest


def source_digest(fm):
    content = review_content(fm)
    for mark in content.get('reviewer_marks') or []:
        if isinstance(mark, dict):
            for key in ('status', 'result', 'resolved_by', 'resolved_on', 'resolution_record'):
                mark.pop(key, None)
    return review_digest(content)


def lineage_path(root, draft):
    rel = draft.resolve().relative_to(root.resolve()).as_posix()
    return root / 'logs/portal/source_lineage' / (hashlib.sha256(rel.encode()).hexdigest() + '.json')


def record_write(root, draft, before_bytes, before_fm, after_bytes, after_fm):
    if before_bytes == after_bytes:
        return
    path = lineage_path(root, draft)
    rows = read_lineage(path)
    rows.append({'draft': draft.resolve().relative_to(root.resolve()).as_posix(),
                 'before_sha256': hashlib.sha256(before_bytes).hexdigest(),
                 'after_sha256': hashlib.sha256(after_bytes).hexdigest(),
                 'before_digest': review_digest(before_fm), 'after_digest': review_digest(after_fm),
                 'before_source_digest': source_digest(before_fm), 'after_source_digest': source_digest(after_fm)})
    path.parent.mkdir(parents=True, exist_ok=True)
    from promotion_transaction import atomic_write
    atomic_write(path, json.dumps(rows, indent=2) + '\n')


def source_hashes(root, draft, raw_bytes, fm):
    current = hashlib.sha256(raw_bytes).hexdigest()
    hashes = {current}
    path = lineage_path(root, draft)
    if not path.exists():
        return hashes
    rows = read_lineage(path)
    digest = review_digest(fm)
    source = source_digest(fm)
    rel = draft.resolve().relative_to(root.resolve()).as_posix()
    for row in reversed(rows):
        if row.get('after_sha256') != current:
            continue
        if (row.get('draft') != rel or row.get('after_digest') != digest
                or row.get('before_source_digest') != source or row.get('after_source_digest') != source):
            break
        current, digest = row['before_sha256'], row['before_digest']
        hashes.add(current)
    return hashes


def read_lineage(path):
    rows = json.loads(path.read_text()) if path.exists() else []
    required = {'draft','before_sha256','after_sha256','before_digest','after_digest','before_source_digest','after_source_digest'}
    if not isinstance(rows, list) or any(not isinstance(row, dict) or not required <= row.keys() for row in rows):
        raise ValueError('Invalid source lineage records; preserve for manual recovery')
    return rows
