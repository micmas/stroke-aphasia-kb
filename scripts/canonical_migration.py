"""Prepare hash-bound canonical move/consolidation proposals; never apply them.

The bundle contains exact before/after text, finding/entry permalink crosswalks,
source excerpts and existing review provenance. It is a human decision packet,
not a scientific approval. No finding is dropped or silently deduplicated.
"""
from __future__ import annotations

import argparse
import copy
import difflib
import hashlib
import json
from pathlib import Path
import re

import yaml
from aphasia_kb import parse_markdown, _validate_v2_entry
from pipeline_files import BUCKETS

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = 'logs/canonical_migrations/permalinks.json'


def sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def canonical_path(root, relative):
    path = Path(relative)
    if (path.is_absolute() or len(path.parts) != 2 or path.parts[0] not in BUCKETS
            or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*\.md', path.name)):
        raise ValueError('Expected a repository-relative canonical Markdown path')
    result = root / path
    if result.is_symlink() or result.resolve().parent != (root / path.parts[0]).resolve():
        raise ValueError('Canonical path must not be a symlink or escape its bucket')
    result.resolve().relative_to(root.resolve())
    return result


def serialize(fm, body):
    return '---\n' + yaml.safe_dump(fm, sort_keys=False, allow_unicode=True) + '---\n' + body


def read_entry(root, relative):
    path = canonical_path(root, relative)
    fm, body = parse_markdown(path)
    if fm.get('id') != path.stem or fm.get('status') != 'approved':
        raise ValueError('Only approved canonical entries with matching filename/id may move')
    ids = [f.get('id') for f in fm.get('findings', [])]
    if not ids or len(set(ids)) != len(ids) or any(not isinstance(i, str) for i in ids):
        raise ValueError('Source findings must have unique explicit IDs')
    return fm, body, path.read_text(encoding='utf-8')


def load_permalinks(root):
    path = root / REGISTRY
    if not path.exists():
        return {'entries': {}, 'findings': {}}
    path.resolve().relative_to(root.resolve())
    data = json.loads(path.read_text())
    if set(data) != {'entries', 'findings'} or any(not isinstance(v, dict) for v in data.values()):
        raise ValueError('Invalid canonical permalink registry')
    return data


def _alias(mapping, old, new):
    if old == new:
        return
    if old in mapping and mapping[old] != new:
        raise ValueError('Conflicting permalink alias: ' + old)
    mapping[old] = new
    # Flatten earlier migrations and refuse cycles.
    for key in list(mapping):
        seen = {key}
        value = mapping[key]
        while value in mapping:
            if value in seen:
                raise ValueError('Cyclic permalink aliases')
            seen.add(value)
            value = mapping[value]
        mapping[key] = value


def plan(root, spec):
    root = Path(root).resolve()
    if set(spec) != {'source', 'destination', 'kind', 'finding_ids', 'reason'}:
        raise ValueError('Specify source, destination, kind, finding_ids and reason only')
    source, destination = spec['source'], spec['destination']
    if source == destination or not str(spec['reason']).strip():
        raise ValueError('A distinct destination and explicit reason are required')
    source_fm, source_body, before_source = read_entry(root, source)
    target_path = canonical_path(root, destination)
    source_id, target_id = source_fm['id'], target_path.stem
    mapping = spec['finding_ids']
    ids = [f['id'] for f in source_fm['findings']]
    if not isinstance(mapping, dict) or set(mapping) != set(ids):
        raise ValueError('Every source finding needs an explicit destination finding ID')
    if len(set(mapping.values())) != len(ids) or any(not isinstance(i, str) or not re.fullmatch(r'f[1-9][0-9]*', i) for i in mapping.values()):
        raise ValueError('Destination finding IDs must be unique f<n> values')
    if target_path.exists():
        target_fm, target_body, before_target = read_entry(root, destination)
        if target_fm.get('kind') != spec['kind']:
            raise ValueError('Consolidation cannot change the existing destination kind')
        if set(mapping.values()) & {f['id'] for f in target_fm['findings']}:
            raise ValueError('Destination finding ID collision; choose IDs explicitly')
        after_fm = copy.deepcopy(target_fm)
        after_fm['findings'] += [dict(copy.deepcopy(f), id=mapping[f['id']]) for f in source_fm['findings']]
        # Full source prose and all source-level provenance remain in the immutable bundle.
        after_body = target_body
    else:
        before_target = None
        after_fm = copy.deepcopy(source_fm)
        after_fm.update(id=target_id, kind=spec['kind'])
        for f in after_fm['findings']:
            f['id'] = mapping[f['id']]
        after_body = source_body
    if target_path.parent.name == 'impairments' and spec['kind'] != 'impairment':
        raise ValueError('Impairments destination requires kind=impairment')
    # Never re-stamp or upgrade any existing review while reorganizing records.
    issues = []
    _validate_v2_entry(after_fm, destination, issues)
    after_target = serialize(after_fm, after_body)
    registry = load_permalinks(root)
    crosswalk = []
    for f in source_fm['findings']:
        old, new = source + '/' + f['id'], destination + '/' + mapping[f['id']]
        _alias(registry['findings'], old, new)
        _alias(registry['findings'], source_id + '/' + f['id'], new)
        crosswalk.append({'before': old, 'after': new, 'citation': f.get('citation'),
                          'target': f.get('target'), 'target_kind': f.get('target_kind'),
                          'claim': f.get('claim'), 'method': f.get('method'),
                          'statistics': f.get('statistics'), 'review': f.get('review'),
                          'source_passages': f.get('source_passages', [])})
    _alias(registry['entries'], source_id, target_id)
    dependencies = {}
    references = []
    for bucket in BUCKETS:
        for p in sorted((root / bucket).glob('*.md')):
            relative = str(p.relative_to(root))
            dependencies[relative] = sha(p.read_text(encoding='utf-8'))
            fm, _ = parse_markdown(p)
            for f in fm.get('findings', []):
                if source_id != target_id and f.get('target') == source_id:
                    references.append({'path': relative, 'finding': f.get('id'), 'target': source_id})
            if relative != source and fm.get('id') == source_id:
                raise ValueError('Source entry ID is ambiguous across canonical buckets')
            if relative not in (source, destination) and fm.get('id') == target_id:
                raise ValueError('Destination entry ID already exists in another bucket')
    registry_path = root / REGISTRY
    old_registry = registry_path.read_text() if registry_path.exists() else None
    changes = [
        {'path': destination, 'before': before_target, 'after': after_target},
        {'path': REGISTRY, 'before': old_registry, 'after': json.dumps(registry, indent=2, sort_keys=True) + '\n'},
        {'path': source, 'before': before_source, 'after': None},
    ]
    for change in changes:
        change['before_sha256'] = sha(change['before']) if change['before'] is not None else None
        change['after_sha256'] = sha(change['after']) if change['after'] is not None else None
    result = {'schema_version': 1, 'status': 'proposal_only', 'scientific_approval': False,
              'spec': spec, 'canonical_snapshot': dependencies,
              'source_metadata': {k: v for k, v in source_fm.items() if k != 'findings'},
              'crosswalk': crosswalk, 'changes': changes, 'validation_issues': issues,
              'incoming_target_references': references,
              'decisions_required': ['Confirm entry mapping and kind', 'Confirm every finding ID; retain all distinct outcomes',
                                     'Confirm existing source and review provenance is sufficient for reorganization']}
    if references:
        result['decisions_required'].append('Resolve the listed incoming target references explicitly before applying')
    if issues:
        result['decisions_required'].append('Resolve or explicitly review existing validation issues; this is not an apply-ready bundle')
    result['plan_sha256'] = sha(json.dumps(result, sort_keys=True, default=str))
    return result


def check_current(root, proposal):
    """Reject stale or edited proposals without touching any repository file."""
    copy_plan = {k: v for k, v in proposal.items() if k != 'plan_sha256'}
    if sha(json.dumps(copy_plan, sort_keys=True, default=str)) != proposal.get('plan_sha256'):
        raise ValueError('Proposal digest does not match')
    current = plan(root, proposal['spec'])
    if current['plan_sha256'] != proposal['plan_sha256']:
        raise ValueError('Canonical files or permalink registry changed; regenerate and review the proposal')
    return True


def main():
    ap = argparse.ArgumentParser(__doc__)
    ap.add_argument('--root', type=Path, default=ROOT)
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument('--spec', type=Path)
    group.add_argument('--check', type=Path)
    ap.add_argument('--out', type=Path)
    args = ap.parse_args()
    if args.check:
        check_current(args.root, json.loads(args.check.read_text()))
        print('Proposal matches current canonical state; human decisions remain required.')
        return
    if not args.out or args.out.resolve().is_relative_to(args.root.resolve()):
        ap.error('--out must be outside the checkout')
    proposal = plan(args.root, json.loads(args.spec.read_text()))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(proposal, indent=2, default=str) + '\n')
    patch = ''.join(''.join(difflib.unified_diff(
        (c['before'] or '').splitlines(True), (c['after'] or '').splitlines(True),
        fromfile='a/' + c['path'] if c['before'] is not None else '/dev/null',
        tofile='b/' + c['path'] if c['after'] is not None else '/dev/null')) for c in proposal['changes'])
    args.out.with_suffix('.patch').write_text(patch)
    print(proposal['plan_sha256'] + ' proposal only; no canonical files changed')


if __name__ == '__main__':
    main()
