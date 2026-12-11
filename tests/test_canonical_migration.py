import copy
import json
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import canonical_migration as cm


def write(root, path, entry_id, findings):
    p = root / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(cm.serialize(dict(schema_version=2, id=entry_id, name=entry_id,
        kind='network', status='approved', created_by='agent:original', created_on='2026-01-01',
        findings=findings, reviewer='human:recorded'), '\nOriginal prose.\n'))
    return p


def finding(i='f1', target='linguistic', direction='no_effect'):
    return dict(id=i, target=target, target_kind='impairment', citation='@Akkad2023',
                direction=direction, claim='Distinct outcome', notes='Preserve this caveat.',
                review={'reviewer': 'human:recorded', 'tier': 'B'})


def setup(root):
    source = write(root, 'regions/old.md', 'old', [finding()])
    dest = write(root, 'regions/new.md', 'new', [finding(target='nonlinguistic', direction='likely'), finding('f2')])
    spec = dict(source='regions/old.md', destination='regions/new.md', kind='network',
                finding_ids={'f1': 'f3'}, reason='Same anatomical entity; distinct outcomes')
    return source, dest, spec


def test_consolidation_preserves_distinct_results_provenance_and_permalinks(tmp_path):
    source, dest, spec = setup(tmp_path)
    before = {p: p.read_bytes() for p in (source, dest)}
    p = cm.plan(tmp_path, spec)
    fm = yaml.safe_load(p['changes'][0]['after'].split('---', 2)[1])
    assert fm['findings'][-1] == dict(finding(), id='f3')
    assert [f['id'] for f in fm['findings']] == ['f1', 'f2', 'f3']
    assert p['changes'][-1]['before'] == source.read_text()
    aliases = json.loads(p['changes'][1]['after'])
    assert aliases['entries'] == {'old': 'new'}
    assert aliases['findings']['regions/old.md/f1'] == 'regions/new.md/f3'
    assert aliases['findings']['old/f1'] == 'regions/new.md/f3'
    assert {p: p.read_bytes() for p in before} == before
    assert cm.check_current(tmp_path, p)


def test_bucket_move_retains_identity(tmp_path):
    source, _, spec = setup(tmp_path)
    spec.update(destination='impairments/old.md', kind='impairment', finding_ids={'f1':'f1'})
    p = cm.plan(tmp_path, spec)
    fm = yaml.safe_load(p['changes'][0]['after'].split('---',2)[1])
    assert fm['id'] == 'old' and fm['kind'] == 'impairment'
    assert fm['findings'] == [finding()]
    assert json.loads(p['changes'][1]['after'])['entries'] == {}
    assert source.exists() and not (tmp_path/'impairments').exists()


@pytest.mark.parametrize('mapping', [{'f1':'f1'}, {}, {'f1':'../f3'}, {'f1':'f3','f2':'f4'}])
def test_ids_are_explicit_and_collisions_fail(tmp_path, mapping):
    _, _, spec = setup(tmp_path)
    spec['finding_ids'] = mapping
    with pytest.raises(ValueError): cm.plan(tmp_path, spec)


def test_stale_and_tampered_plans_rejected(tmp_path):
    source, dest, spec = setup(tmp_path)
    p = cm.plan(tmp_path, spec)
    changed = copy.deepcopy(p); changed['changes'][0]['after'] += 'tampered'
    with pytest.raises(ValueError, match='digest'): cm.check_current(tmp_path, changed)
    dest.write_text(dest.read_text()+'concurrent edit\n')
    with pytest.raises(ValueError, match='changed'): cm.check_current(tmp_path, p)
    assert source.exists()


def test_incoming_references_are_explicit_decisions(tmp_path):
    _, _, spec = setup(tmp_path)
    write(tmp_path, 'regions/ref.md', 'ref', [finding(target='old')])
    p = cm.plan(tmp_path, spec)
    assert p['incoming_target_references'] == [{'path':'regions/ref.md','finding':'f1','target':'old'}]
    assert any('incoming' in d for d in p['decisions_required'])


@pytest.mark.parametrize('path', ['../outside.md', '/tmp/a.md', 'drafts/old.md', 'regions/../a.md'])
def test_path_boundary(tmp_path, path):
    with pytest.raises(ValueError): cm.canonical_path(tmp_path, path)


def test_alias_chain_flattens_and_conflicts_fail():
    aliases = {'first/f1':'old/f1'}
    cm._alias(aliases, 'old/f1', 'new/f3')
    assert aliases['first/f1'] == 'new/f3'
    with pytest.raises(ValueError): cm._alias(aliases, 'old/f1', 'other/f1')
    with pytest.raises(ValueError): cm._alias(aliases, 'new/f3', 'first/f1')


def test_new_unrelated_canonical_file_invalidates_snapshot(tmp_path):
    _, _, spec = setup(tmp_path)
    proposal = cm.plan(tmp_path, spec)
    write(tmp_path, 'regions/later.md', 'later', [finding()])
    with pytest.raises(ValueError, match='changed'): cm.check_current(tmp_path, proposal)


def test_symlink_is_not_a_canonical_record(tmp_path):
    source, _, spec = setup(tmp_path)
    alias = tmp_path/'regions/link.md'
    alias.symlink_to(source)
    with pytest.raises(ValueError, match='symlink'): cm.canonical_path(tmp_path, 'regions/link.md')
