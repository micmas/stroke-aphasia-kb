"""Freeze full-text-included Dysphagia sources. No models, screening writes or publication."""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import tomllib
import urllib.request

from source_limits import source_hold

ROOT = Path(__file__).resolve().parents[1]
ID = re.compile(r'DYS-[a-f0-9]{16}')
CHAPTER_CONFIG = {
    'dysphagia': (ID, 'dysphagia-review', 'dysphagia-kb-private'),
    'participation': (re.compile(r'PLE-[a-f0-9]{16}'), 'practice-review', 'stroke-kb-practice-private'),
}
STAGES = {'title_abstract', 'full_text'}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')


def validate_snapshot(snapshot, chapter="dysphagia"):
    if snapshot.get('chapter') != chapter or not snapshot.get('captured_at'):
        raise ValueError(f'A dated {chapter.title()} screening snapshot is required')
    if not isinstance(snapshot.get('decisions'), list):
        raise ValueError('Snapshot decisions must be a list')
    seen = set()
    for row in snapshot['decisions']:
        if not CHAPTER_CONFIG[chapter][0].fullmatch(str(row.get('id', ''))) or row.get('stage') not in STAGES:
            raise ValueError('Invalid screening record or stage')
        if row.get('decision') not in {'include', 'exclude', 'pending', 'unsure'} or not isinstance(row.get('reviewer'), str) or not row['reviewer'].strip():
            raise ValueError('Unknown decision or missing reviewer; resolve before preparation')
        key = (row['id'], row['stage'], row['reviewer'])
        if key in seen:
            raise ValueError('Snapshot must contain current decisions, not duplicate/history rows')
        seen.add(key)


def eligible(snapshot, record_id):
    rows = [r for r in snapshot['decisions'] if r['id'] == record_id]
    return eligible_rows(rows)


def eligible_rows(rows):
    # Conflicts remain held, even if another reviewer included the paper.
    ft = [r for r in rows if r['stage'] == 'full_text']
    ta = {r['reviewer']: r['decision'] for r in rows if r['stage'] == 'title_abstract'}
    return (bool(ft) and all(r['decision'] == 'include' and ta.get(r['reviewer']) == 'include' for r in ft)
            and not any(r['decision'] == 'exclude' for r in rows))


def remote_snapshot(chapter="dysphagia"):
    """One read-only D1 query, using the collector's existing private credential handling."""
    from collect_open_access import R2
    _, deployment, bucket = CHAPTER_CONFIG[chapter]
    config = tomllib.loads((ROOT / 'deployment' / deployment / 'wrangler.toml').read_text())
    database = config['d1_databases'][0]['database_id']
    store = R2(bucket)
    sql = ("SELECT 'title_abstract' AS stage, record_id, reviewer, value FROM screening_decisions "
           "WHERE record_id IN (SELECT record_id FROM fulltext_decisions) "
           "UNION ALL SELECT 'full_text' AS stage, record_id, reviewer, value FROM fulltext_decisions")
    request = urllib.request.Request(
        f"https://api.cloudflare.com/client/v4/accounts/{os.environ['CLOUDFLARE_ACCOUNT_ID']}/d1/database/{database}/query",
        data=json.dumps({'sql': sql}).encode(),
        headers={'Authorization': 'Bearer ' + store.auth_token(), 'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=60) as response:
        data = json.load(response)
    if not data.get('success') or len(data.get('result', [])) != 1 or not data['result'][0].get('success'):
        raise ValueError('Screening snapshot query failed; nothing queued')
    rows = []
    for row in data['result'][0]['results']:
        value = json.loads(row['value'])
        if value.get('id') != row['record_id']:
            raise ValueError('Screening identity mismatch')
        rows.append({**value, 'id': row['record_id'], 'stage': row['stage'], 'reviewer': row['reviewer']})
    snapshot = {'chapter': chapter, 'captured_at': now(), 'source': 'Cloudflare D1 current decisions',
                'database_id': database, 'scope': 'all saved reviewers', 'decisions': rows}
    validate_snapshot(snapshot, chapter)
    return snapshot


def csv_snapshot(path, chapter="dysphagia"):
    with path.open(encoding='utf-8-sig', newline='') as handle:
        rows = list(csv.DictReader(handle))
    snapshot = {'chapter': chapter, 'captured_at': now(), 'source': str(path.resolve()),
                'source_sha256': digest(path), 'scope': 'reviewers present in exported CSV only', 'decisions': rows}
    validate_snapshot(snapshot, chapter)
    return snapshot


def validate_selection(manifest, row, chapter="dysphagia"):
    snapshot = manifest.get('screening_snapshot', {})
    validate_snapshot(snapshot, chapter)
    if hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest() != manifest.get('screening_sha256'):
        raise ValueError('Frozen screening snapshot checksum mismatch')
    if not eligible(snapshot, row.get('record_id')):
        raise ValueError(f'{chapter.title()} extraction requires unconflicted full-text inclusion')
    if row.get('key') != row.get('record_id', '').replace('-', '_'):
        raise ValueError(f'{chapter.title()} citation key must preserve screening identity')


def local_sources(pdf_dir, mapping=None, chapter="dysphagia"):
    result = {}
    for sidecar in sorted(pdf_dir.rglob('*.source.json')):
        data = json.loads(sidecar.read_text())
        record_id = data.get('id', '')
        if not CHAPTER_CONFIG[chapter][0].fullmatch(record_id):
            continue
        pdf = sidecar.with_suffix('').with_suffix('.pdf')
        result.setdefault(record_id, []).append({
            'pdf': str(pdf), 'pdf_sha256': data.get('source', {}).get('sha256'),
            'title': data.get('title'), 'doi': data.get('doi'),
            'licence_evidence': data.get('source') or {'category': 'unknown'},
            'source_receipt': str(sidecar), 'source_receipt_sha256': digest(sidecar)})
    if mapping:
        entries = json.loads(mapping.read_text())
        if not isinstance(entries, list):
            raise ValueError('Sources mapping must be a list of {id, pdf, licence_evidence} records')
        for item in entries:
            if not CHAPTER_CONFIG[chapter][0].fullmatch(str(item.get('id', ''))) or not item.get('licence_evidence'):
                raise ValueError('Explicit source mapping requires a chapter-specific ID and licence metadata (unknown may be explicit)')
            path = Path(item['pdf'])
            if not path.is_absolute():
                path = mapping.parent / path
            # Explicit mapping resolves multiple downloaded copies; duplicate mappings are rejected.
            if sum(i.get('id') == item['id'] for i in entries) != 1:
                raise ValueError('Duplicate explicit source mapping')
            result[item['id']] = [{**item, 'pdf': str(path.resolve()), 'explicit_source_mapping': str(mapping.resolve()),
                                   'source_mapping_sha256': digest(mapping)}]
    return result


def prepare(snapshot, pdf_dir, output, mapping=None, records=None, limit=None, allow_long_papers=False, chapter="dysphagia"):
    if output.exists():
        raise ValueError('Manifest already exists; choose a new path to preserve the frozen cohort')
    validate_snapshot(snapshot, chapter)
    grouped = {}
    for row in snapshot['decisions']:
        grouped.setdefault(row['id'], []).append(row)
    ids = sorted(record_id for record_id, rows in grouped.items() if eligible_rows(rows))
    if records:
        if set(records) - set(ids):
            raise ValueError('Requested records lack unconflicted full-text inclusion')
        ids = [record_id for record_id in ids if record_id in records]
    sources = local_sources(pdf_dir, mapping, chapter)
    papers, pending = [], []
    for record_id in ids:
        options = sources.get(record_id, [])
        if len(options) != 1:
            pending.append({'id': record_id, 'reason': 'Main PDF missing' if not options else 'Multiple sources; supply an explicit mapping'})
            continue
        source = options[0]
        pdf = Path(source['pdf'])
        if not pdf.is_file() or pdf.suffix.lower() != '.pdf' or pdf.stem.endswith('_annotated'):
            pending.append({'id': record_id, 'reason': 'Readable original main PDF required'})
            continue
        sha = digest(pdf)
        if source.get('source_receipt') and (not source.get('pdf_sha256') or source['pdf_sha256'] != sha):
            pending.append({'id': record_id, 'reason': 'Collected PDF checksum differs from receipt'})
            continue
        if source.get('pdf_sha256') and source['pdf_sha256'] != sha:
            pending.append({'id': record_id, 'reason': 'Mapped PDF checksum mismatch'})
            continue
        try:
            hold = source_hold(pdf, allow_long_papers)
        except Exception:
            hold = {'reason': 'PDF cannot be opened; source preparation required'}
        if hold:
            pending.append({'id': record_id, **hold})
            continue
        if limit is not None and len(papers) >= limit:
            pending.append({'id': record_id, 'reason': 'Outside this pilot limit'})
            continue
        key = record_id.replace('-', '_')
        papers.append({**source, 'key': key, 'citation': '@' + key, 'record_id': record_id,
                       'chapter': chapter, 'pdf': str(pdf.resolve()), 'pdf_sha256': sha,
                       'processing': 'local_only; source review and publication rights checked separately',
                       **({'allow_long_paper': True} if allow_long_papers else {})})
    data = {'chapter': chapter, 'source_scope': 'main_paper_only', 'created_at': now(),
            'screening_snapshot': snapshot,
            'screening_sha256': hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest(),
            'selection': 'Full-text includes only; any exclusion or unresolved full-text conflict holds the record. Screening frozen at preparation; prepare a new manifest after decisions change.',
            'papers': papers, 'pending': pending}
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x') as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False)
        handle.write('\n')
    print(f'{len(papers)} ready; {len(pending)} pending; {len(ids)} eligible full-text includes. No models started.')
    for row in pending:
        print(f"  {row['id']}: {row['reason']}")
    print(f'Manifest: {output}')
    return data


def main(chapter="dysphagia"):
    parser = argparse.ArgumentParser(description=f'Freeze full-text-included {chapter.title()} sources. No inference or screening changes.')
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--remote', action='store_true', help='Read current decisions from the chapter screening database')
    source.add_argument('--decisions-csv', type=Path, help='Current Download decisions CSV from the chapter portal; only exported reviewers are checked')
    source.add_argument('--snapshot', type=Path, help='Previously saved chapter screening snapshot JSON')
    parser.add_argument('--pdf-dir', type=Path, required=True, help='Incoming chapter folder with PDF .source.json receipts')
    parser.add_argument('--sources', type=Path, help='Explicit ID-to-main-PDF mapping for uploaded or prepared sources')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--records', nargs='+')
    parser.add_argument('--limit', type=int, help='Limit ready papers for an initial pilot')
    parser.add_argument('--allow-long-papers', action='store_true')
    parser.add_argument('--wrangler', help='Path to the signed-in Wrangler installation')
    parser.add_argument('--account-id')
    args = parser.parse_args()
    if args.limit is not None and args.limit <= 0:
        parser.error('Limit must be positive')
    if args.wrangler:
        os.environ['STROKE_KB_WRANGLER'] = args.wrangler
    if args.account_id:
        os.environ['CLOUDFLARE_ACCOUNT_ID'] = args.account_id
    if args.output.exists():
        parser.error('Manifest already exists; choose a new output path')
    snapshot = remote_snapshot(chapter) if args.remote else csv_snapshot(args.decisions_csv, chapter) if args.decisions_csv else json.loads(args.snapshot.read_text())
    result = prepare(snapshot, args.pdf_dir.resolve(), args.output.resolve(), args.sources,
                     args.records, args.limit, args.allow_long_papers, chapter)
    return 0 if result['papers'] else 1


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (ValueError, RuntimeError, OSError, KeyError) as error:
        raise SystemExit(f'Preparation stopped: {error}. No models or screening changes.')
