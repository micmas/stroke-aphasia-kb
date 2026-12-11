"""Apply an exact user-authorized source-location correction, never approve science.

Uses the existing promotion lock and recoverable promotion journal. The immutable
source-correction audit retains the complete preimage, exact replacement passages
and user authorization. Interrupted transactions require explicit recovery before
another operation; this command does not replay unrelated pending work.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import fcntl
import hashlib
import json
from pathlib import Path

import pymupdf

import canonical_migration as cm
from canonical_migration_apply import check_no_pending, safe_path
from pipeline_files import atomic_write
from promotion_transaction import commit


def apply(root, proposal_path, authorization_path, actor, execute=False):
    root = Path(root).resolve()
    proposal_bytes = Path(proposal_path).read_bytes()
    proposal = json.loads(proposal_bytes)
    authorization = json.loads(Path(authorization_path).read_text())
    proposal_hash = hashlib.sha256(proposal_bytes).hexdigest()
    if (authorization.get('proposal_sha256') != proposal_hash
            or authorization.get('confirmed') is not True
            or authorization.get('purpose') != 'source_location_correction'
            or authorization.get('scientific_approval') is not False
            or not str(authorization.get('authorized_by') or '').strip()
            or not str(authorization.get('decision_reference') or '').strip()):
        raise ValueError('Exact source-correction authorization required')
    if not actor.startswith(('agent:', 'human:')) or not actor.split(':', 1)[1].strip():
        raise ValueError('Name the actual correction operator')
    relative = str(Path(proposal['source_path']).relative_to(root))
    canonical = safe_path(root, relative)
    cm.canonical_path(root, relative)
    pdf = Path(proposal['pdf'])
    if hashlib.sha256(pdf.read_bytes()).hexdigest() != proposal['pdf_sha256']:
        raise ValueError('Source PDF hash changed')
    with safe_path(root, '.promotion.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        check_no_pending(root)
        before = canonical.read_text()
        if (cm.sha(before) != proposal['source_sha256']
                or before != proposal['original_full_record_text']):
            raise ValueError('Canonical source preimage changed')
        fm, body = cm.parse_markdown(canonical)
        findings = [f for f in fm.get('findings', []) if f.get('id') == proposal['finding_id']]
        if fm.get('status') != 'approved' or len(findings) != 1:
            raise ValueError('Expected one existing approved finding')
        finding = findings[0]
        indices = proposal['passage_indices_zero_based']
        originals, proposed = proposal['original'], proposal['proposed']
        passages = finding.get('source_passages', [])
        if (not indices or len(indices) != len(originals) or len(indices) != len(proposed)
                or any(type(i) is not int or not 0 <= i < len(passages) for i in indices)
                or len(set(indices)) != len(indices)):
            raise ValueError('Invalid source-passage indices')
        with pymupdf.open(pdf) as document:
            for index, old, new in zip(indices, originals, proposed):
                if passages[index] != old:
                    raise ValueError('Original passage differs from approved proposal')
                if ({k: v for k, v in old.items() if k not in ('page', 'quote')}
                        != {k: v for k, v in new.items() if k not in ('page', 'quote')}):
                    raise ValueError('Only passage page and quotation may change')
                page, quote = new.get('page'), new.get('quote')
                if (type(page) is not int or not 1 <= page <= len(document)
                        or not isinstance(quote, str) or len(quote.strip()) < 20
                        or document[page - 1].get_text().count(quote) != 1):
                    raise ValueError('Proposed passage must occur exactly once on its PDF page')
        if not execute:
            return f'Validated {len(indices)} exact passage replacements; no canonical mutation'
        today = dt.date.today().isoformat()
        audit = dict(proposal=proposal, proposal_sha256=proposal_hash,
                     authorization=authorization, operator=actor, date=today,
                     scientific_approval=False)
        audit_text = json.dumps(audit, ensure_ascii=False, sort_keys=True, indent=2) + '\n'
        audit_name = cm.sha(audit_text) + '.json'
        audit_relative = 'logs/source_corrections/' + audit_name
        for index, new in zip(indices, proposed):
            passages[index] = copy.deepcopy(new)
        finding.setdefault('edits', []).append(dict(
            by=actor, date=today, fields=['source_passages'], record=audit_relative,
            authorization=authorization, source_pdf_sha256=proposal['pdf_sha256'],
            original_passages=originals, proposed_passages=proposed,
            passage_indices_zero_based=indices, scientific_approval=False,
            note='User-authorized source-location correction; original claims, flags and approval history preserved.'))
        after = cm.serialize(fm, body)
        audit_path = safe_path(root, audit_relative)
        if audit_path.exists() and audit_path.read_text() != audit_text:
            raise ValueError('Existing source-correction audit differs')
        stage = safe_path(root, 'drafts/_review/source-correction-' + audit_name)
        atomic_write(audit_path, audit_text)
        atomic_write(stage, audit_text)
        line = f'{today} | SOURCE-CORRECTED | {finding.get("citation")} | {fm["id"]} {finding["id"]} | operator: {actor} | record: {audit_relative}\n'
        commit(root, stage, canonical, after, safe_path(root, 'logs/extraction_log.md'), line,
               record_ids=[audit_relative])
        return str(audit_path)


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('--root', type=Path, default=cm.ROOT)
    parser.add_argument('--proposal', type=Path, required=True)
    parser.add_argument('--authorization', type=Path, required=True)
    parser.add_argument('--actor', required=True)
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args()
    print(apply(args.root, args.proposal, args.authorization, args.actor, args.execute))


if __name__ == '__main__':
    main()
