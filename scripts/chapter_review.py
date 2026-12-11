"""Apply version-bound chapter reviews from the shared GitHub inbox.

The portal and this canonical-write boundary use the same review validator.
Saved work is not a submission; a submitted assessment is not necessarily approval.
"""
from pathlib import Path
import copy
import datetime as dt
import hashlib
import json
import re
import subprocess

PATH = re.compile(r'^dysphagia/(DYS_[a-f0-9]{16})/(U\d+|F[a-f0-9]{16})$')


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
    temporary.replace(path)


def validate(review, finding, binding, approver, root):
    payload = dict(review=review, finding=finding, binding=binding, approver=approver)
    result = subprocess.run(['node', str(root/'scripts/validate_chapter_review.mjs')],
        input=json.dumps(payload), text=True, capture_output=True, check=True)
    return json.loads(result.stdout)['error']


def apply_record(root, record, by, approver, execute, promote, *, automatic_audit=None):
    root = Path(root)
    if by.startswith('model:'):
        from automatic_approval import require_enabled
        try:
            require_enabled(root)
        except ValueError as exc:
            return 'blocked', str(exc)
    match = PATH.fullmatch(str(record.get('id', '')))
    if not match or record.get('chapter') != 'dysphagia':
        return 'blocked', 'Invalid chapter or finding path'
    paper, unit = match.groups()
    base = root/'chapters/dysphagia'
    packet_path = base/'packets'/f'{paper}.json'
    if not packet_path.exists():
        return 'stale', 'This paper has no current registered review packet'
    packet = json.loads(packet_path.read_text())
    finding = next((f for f in packet['findings'] if f['source_path'] == record['id']), None)
    binding = packet['bindings'].get(record['id'])
    if not finding or not binding:
        return 'stale', 'This finding is no longer in the current review packet'
    review = record.get('review', {})
    if review.get('digest') != binding['digest']:
        return 'stale', 'The source or finding changed; the assessment is preserved but needs a new review'
    if by.startswith('model:'):
        from chapter_auto_review import validate_automatic_audit
        error = validate_automatic_audit(root, packet, finding, binding, record, by, automatic_audit)
        if error:
            return 'blocked', error
    reviewer = by if by.startswith('model:') else 'human:'+by.removeprefix('human:')
    error = validate(review, finding, binding, approver, root)
    if error:
        return 'blocked', error
    record_id = record.get('_record') or record.get('submission_id')
    if not record_id:
        return 'blocked', 'Submission identity is missing'
    canonical = base/'approved'/paper/f'{unit}.json'
    if canonical.exists():
        existing = json.loads(canonical.read_text())
        if existing.get('review', {}).get('record') == record_id:
            if execute:
                key=hashlib.sha256(record_id.encode()).hexdigest()
                write_json(base/'receipts'/f'{key}.json', dict(path=record['id'],digest=binding['digest'],record=record_id,
                    reviewer=existing['review']['reviewer'],submitted=record.get('submitted'),
                    applied_at=existing['publication']['approved_at'],verdict='approve',status='applied',published=True))
            return 'applied', 'This approval was already published; no duplicate created'
        return 'blocked', 'A published finding already uses this identity; reconcile the existing finding before replacing it'
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    receipt = dict(path=record['id'], digest=binding['digest'], record=record_id,
        reviewer=reviewer, submitted=record.get('submitted'), applied_at=now,
        verdict=review.get('verdict') or '', status='recorded', published=False)
    if review.get('verdict') == 'approve' and approver and promote:
        result = copy.deepcopy(finding)
        one = review['findings'][finding['id']]
        result.update(one.get('edits') or {})
        for i, passage in (one.get('passageEdits') or {}).items():
            result['source_passages'][int(i)].update(passage)
        result['source_passages'].extend(copy.deepcopy(one.get('added') or []))
        result['source_status'] = 'approved'
        if result.get('clinical_source_kind') in {'region','predictor','therapy','review'}:
            result['source_kind']=result['clinical_source_kind']
        result['review'] = dict(reviewer=reviewer, reviewed_on=now[:10], record=record_id,
            source_digest=binding['digest'], resolutions=review.get('resolutions', {}))
        result['paper'] = copy.deepcopy(packet['paper'])
        result['publication'] = dict(chapter='dysphagia', approved_at=now,
            source_pdf_sha256=packet['paper']['sha256'])
        if execute:
            write_json(canonical, result)
        receipt.update(status='applied', published=True)
        message = 'Approved finding published to the Dysphagia KB'
    elif review.get('verdict') == 'reject' and approver and promote:
        receipt.update(status='applied', rejected=True)
        message = 'Finding rejected; original packet and assessment retained'
    else:
        message = 'Assessment recorded; no finding approved or published'
    if execute:
        key = hashlib.sha256(record_id.encode()).hexdigest()
        write_json(base/'receipts'/f'{key}.json', receipt)
    return receipt['status'], message


def library(root):
    base = Path(root)/'chapters/dysphagia'
    receipts = [json.loads(p.read_text()) for p in sorted((base/'receipts').glob('*.json'))]
    approved = [json.loads(p.read_text()) for p in sorted((base/'approved').glob('*/*.json'))]
    settled = {(f['source_path'],f['review']['source_digest']): 'approved' for f in approved}
    for r in receipts:
        if r.get('rejected'):
            settled.setdefault((r['path'],r['digest']), 'rejected')
    packets = []
    for path in sorted((base/'packets').glob('*.json')):
        packet = json.loads(path.read_text())
        for f in packet['findings']:
            identity=(f['source_path'],packet['bindings'][f['source_path']]['digest'])
            if identity in settled:
                f['source_status'] = settled[identity]
        packets.append(packet)
    payload = dict(chapter='dysphagia', packets=packets, approved=approved, receipts=receipts)
    payload['updated_at'] = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    return payload


def public_export(root, include_drafts=False):
    """Export only evidence fields; private PDFs, work and review notes stay private."""
    data = library(root)
    findings = copy.deepcopy(data['approved'])
    if include_drafts:
        findings.extend(copy.deepcopy(f) for p in data['packets'] for f in p['findings']
                        if f.get('source_status') not in {'approved', 'rejected'} and f.get('claim'))
    for f in findings:
        for key in ('audit_url', 'original_record_url', 'paper', 'clinical_statement_sources'):
            f.pop(key, None)
        reviewer = str((f.get('review') or {}).get('reviewer') or '')
        f['review_kind'] = ('model' if reviewer.startswith('model:') else 'human') if f.get('source_status') == 'approved' else 'none'
    return dict(schemaVersion=1, chapter='dysphagia', entries={}, findings=findings,
        citations={p['paper']['citation']:p['paper']['title'] for p in data['packets']},
        portal={'url':'https://review.dysphagia-kb.app/'},
        version={'contentDigest':data['updated_at'], 'statuses':['approved','in_review'] if include_drafts else ['approved'],
                 'exportedOn':dt.datetime.now(dt.timezone.utc).isoformat()})
