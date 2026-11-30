"""Freeze only locally included, registered Aphasia papers with no prior extraction evidence."""
import argparse
import collections
import datetime as dt
import hashlib
import json
from pathlib import Path
import re

import screening as S
from paper_paths import resolve_paper, citation_stem
from source_limits import source_hold
from strict_data import load_yaml


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def history(repo, history_dirs, facts):
    """Conservative, auditable identity index. A failed attempt is recovery, not new work."""
    keys, hashes = collections.defaultdict(list), collections.defaultdict(list)

    def add(key, reason, checksum=None, record_id=None, doi=None):
        if key:
            keys[str(key).lstrip('@')].append(reason)
        if checksum:
            hashes[checksum].append(reason)
        if record_id:
            keys['id:' + record_id].append(reason)
        if S.norm_doi(doi):
            keys['doi:' + S.norm_doi(doi)].append(reason)

    for key, fact in facts.items():
        if fact.get('drafts') or fact.get('approved_findings') or fact.get('refused'):
            add(key, 'Existing draft, published finding or refused source in primary checkout')
    baseline = repo / 'logs/baseline/2026-11-12.json'
    if baseline.exists():
        for row in json.loads(baseline.read_text()).get('retired_drafts', []):
            for key in row.get('citations', []):
                add(key, 'Previously extracted/retired draft: ' + str(baseline))
    log = repo / 'logs/extraction_log.md'
    if log.exists():
        for line in log.read_text().splitlines():
            if re.search(r'\|\s*(?:RE-)?EXTRACTED\s*\||\|\s*REFUSED\s*\|', line):
                parts = line.split('|')
                for key in re.findall(r'@([A-Za-z0-9_-]+)', parts[2] if len(parts) > 2 else ''):
                    add(key, 'Prior extraction/refusal in ' + str(log))
    for path in (repo / 'papers').glob('*_annotated.pdf'):
        add(citation_stem(path).removesuffix('_annotated'), 'Annotated extraction artifact: ' + str(path))
    checked = set()
    for root in history_dirs:
        if not root.is_dir():
            raise ValueError('History folder is unavailable; refusing to assume every paper is new: ' + str(root))
        for config in root.rglob('batch-config.json'):
            if config.resolve() in checked:
                continue
            checked.add(config.resolve())
            data = json.loads(config.read_text())
            manifest = data.get('manifest', {})
            if manifest.get('chapter', 'aphasia') != 'aphasia':
                continue
            for row in manifest.get('papers', []):
                key = row.get('key', '')
                if not re.fullmatch(r'[A-Za-z0-9_-]+', key):
                    raise ValueError('Invalid identity in previous batch: ' + str(config))
                status = config.parent / key / 'status.json'
                if status.exists():
                    state = json.loads(status.read_text())
                    add(key, f"Prior attempt ({state.get('status', 'unknown')}): {status}", row.get('pdf_sha256'), row.get('record_id'), row.get('doi'))
        # Legacy standalone extraction folders can predate batch manifests.
        for meta in root.rglob('meta.json'):
            data = json.loads(meta.read_text())
            if (data.get('chapter', 'aphasia') == 'aphasia' and data.get('citation') and
                    data.get('pdf_sha256') and (data.get('profile') or data.get('extraction_method'))):
                add(data['citation'], 'Prior extraction artifact: ' + str(meta), data['pdf_sha256'])
    return keys, hashes


def eligible(record):
    if S.stage_of(record)[0] != 'included':
        return False
    current = {}
    for decision in record.get('screening', []):
        if not decision.get('role') and decision.get('stage') in {'title_abstract', 'full_text'}:
            current[(decision.get('by', 'legacy'), decision['stage'])] = decision['decision']
    if any(value == 'exclude' or (stage == 'full_text' and value != 'include')
           for (_, stage), value in current.items()):
        return False
    ta = S.last_decision(record, 'title_abstract')
    return (ta is not None and ta.get('decision') == 'include') or (
        ta is None and record.get('skip_title_abstract') and S.arm_of(record) == 'other')


def prepare(repo, output, history_dirs, limit=None):
    if output.exists():
        raise ValueError('Manifest already exists; preserve the previous batch')
    records = S.load_candidates(repo)
    facts = S.kb_facts(repo)
    keys, hashes = history(repo, history_dirs, facts)
    citations = S.citation_blocks(repo)
    # Propagate history through explicit identifiers, never a fuzzy title match.
    for key, citation in citations.items():
        if S.norm_doi(citation.get('doi')) and keys.get(key.lstrip('@')):
            keys['doi:' + S.norm_doi(citation['doi'])].extend(keys[key.lstrip('@')])
    done_ids, done_dois = {}, {}
    for record in records:
        reasons = keys.get(str(record.get('key', '')).lstrip('@'), [])
        if reasons:
            done_ids[record['id']] = reasons
            if S.norm_doi(record.get('doi')):
                done_dois[S.norm_doi(record['doi'])] = reasons
    inbox_ids = set()
    for path in (repo / 'logs/portal/inbox').glob('*.json'):
        item = json.loads(path.read_text())
        if item.get('kind') in {'screen', 'screening', 'fulltext', 'full_text'}:
            inbox_ids.add(item.get('id'))
    registry_path = repo / 'screening/licences.yaml'
    licences = load_yaml(registry_path.read_text()).get('papers', {}) if registry_path.exists() else {}
    papers, skipped, pending, seen_keys, seen_dois, seen_hashes = [], [], [], set(), set(), set()
    for record in sorted(records, key=lambda r: r['id']):
        if not eligible(record):
            continue
        key = str(record.get('key') or '').lstrip('@')
        doi = S.norm_doi(record.get('doi'))
        item = {'id': record['id'], 'key': key, 'doi': doi}
        reasons = (keys.get(key) or keys.get('id:' + record['id']) or keys.get('doi:' + str(doi))
                   or done_ids.get(record['id']) or done_dois.get(doi))
        if reasons:
            skipped.append({**item, 'reason': 'Previously processed or attempted; explicit recovery required', 'evidence': reasons})
            continue
        if record['id'] in inbox_ids or ('@' + key) in inbox_ids:
            pending.append({**item, 'reason': 'Unapplied portal screening decision; apply it before preparation'})
            continue
        if not re.fullmatch(r'[A-Za-z0-9_-]+', key) or '@' + key not in citations:
            pending.append({**item, 'reason': 'Register the included paper and prepare its main PDF first'})
            continue
        pdf = resolve_paper(repo / 'papers', key + '.pdf')
        if not pdf.is_file() and record.get('pdf_file'):
            name = str(record['pdf_file'])
            if Path(name).name == name and not Path(name).stem.endswith('_annotated'):
                pdf = repo / 'papers' / name
        if not pdf.is_file() or pdf.suffix.lower() != '.pdf' or pdf.stem.endswith('_annotated'):
            pending.append({**item, 'reason': 'Prepared main PDF missing; incoming downloads need registration/preparation'})
            continue
        checksum = sha(pdf)
        if checksum in hashes:
            skipped.append({**item, 'reason': 'Identical PDF already processed or attempted', 'evidence': hashes[checksum]})
            continue
        if key in seen_keys or (doi and doi in seen_dois) or checksum in seen_hashes:
            skipped.append({**item, 'reason': 'Duplicate of another paper selected in this batch'})
            continue
        hold = source_hold(pdf, False)
        if hold:
            pending.append({**item, **hold})
            continue
        if limit is not None and len(papers) >= limit:
            pending.append({**item, 'reason': 'Outside this batch limit'})
            continue
        papers.append({'key': key, 'citation': '@' + key, 'chapter': 'aphasia', 'record_id': record['id'],
                       'doi': doi, 'pdf': str(pdf.resolve()), 'pdf_sha256': checksum,
                       'licence_evidence': licences.get('@' + key) or {'category': 'unknown'},
                       'screening_record': record, 'processing': 'local_only; unapproved source-review aid'})
        seen_keys.add(key); seen_dois.add(doi); seen_hashes.add(checksum)
    data = {'chapter': 'aphasia', 'source_scope': 'main_paper_only', 'papers': papers,
            'pending': pending, 'skipped_existing': skipped, 'created_at': dt.datetime.now(dt.timezone.utc).isoformat(),
            'selection': 'New registered papers with locally applied full-text inclusion only; existing work and attempts are held for explicit recovery.',
            'selection_provenance': {'primary_checkout': str(repo), 'history_roots': list(map(str, history_dirs)),
                                    'candidates_sha256': sha(repo / 'screening/candidates.yaml'),
                                    'citations_sha256': sha(repo / 'citations.md')}}
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x') as handle:
        json.dump(data, handle, indent=2, default=str); handle.write('\n')
    print(f'{len(papers)} new papers ready; {len(skipped)} already processed/attempted; {len(pending)} pending.')
    for row in pending:
        print(f"  {row['id']}: {row.get('reason', row.get('status'))}")
    print(f'Full selection and skip report: {output}')
    return data


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--history-dir', action='append', type=Path, required=True)
    p.add_argument('--limit', type=int)
    a = p.parse_args()
    if a.limit is not None and a.limit < 1:
        p.error('--limit must be positive')
    prepare(a.repo.resolve(), a.output.resolve(), [v.resolve() for v in a.history_dir], a.limit)


if __name__ == '__main__':
    main()
