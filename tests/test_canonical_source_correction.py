import copy
import hashlib
import json
import sys
from pathlib import Path

import pymupdf
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import canonical_migration as cm
import canonical_source_correction as correction


@pytest.fixture
def case(tmp_path):
    pdf = tmp_path / 'source.pdf'
    quotes = ['The inclusion criteria begin on this physical page.',
              'The remaining inclusion criteria continue on this page.']
    with pymupdf.open() as doc:
        for quote in quotes:
            doc.new_page().insert_text((50, 50), quote)
        doc.save(pdf)
    original = [dict(page=1, quote=' '.join(quotes), supports='sample'),
                dict(page=2, quote='Journal header\n' + quotes[1], supports='sample')]
    proposed = [dict(page=i + 1, quote=quote, supports='sample') for i, quote in enumerate(quotes)]
    path = tmp_path / 'regions/entry.md'; path.parent.mkdir()
    fm = dict(id='entry', status='approved', reviewer='human:original', reviewed_on='2020-01-01',
              findings=[dict(id='f1', citation='@Paper', claim='Unchanged null result',
                             provenance={'flags': ['unrelated_pending']},
                             review={'reviewer': 'human:original'}, edits=[{'note': 'Old edit'}],
                             source_passages=original)])
    path.write_text(cm.serialize(fm, 'Original body.\n'))
    proposal = dict(source_path=str(path), finding_id='f1', source_sha256=cm.sha(path.read_text()),
                    pdf=str(pdf), pdf_sha256=hashlib.sha256(pdf.read_bytes()).hexdigest(),
                    passage_indices_zero_based=[0, 1], original=original, proposed=proposed,
                    original_full_record_text=path.read_text())
    p = tmp_path / 'proposal.json'; a = tmp_path / 'authorization.json'
    p.write_text(json.dumps(proposal))
    auth = dict(proposal_sha256=hashlib.sha256(p.read_bytes()).hexdigest(), confirmed=True,
                purpose='source_location_correction', scientific_approval=False,
                authorized_by='test:user', decision_reference='Test exact-text approval')
    a.write_text(json.dumps(auth))
    return tmp_path, p, a, path, pdf, fm


def test_exact_correction_retains_science_flags_history_and_complete_audit(case):
    root, p, a, path, pdf, before = case
    raw = path.read_text()
    assert 'Validated 2' in correction.apply(root, p, a, 'agent:test')
    assert path.read_text() == raw and not (root / 'logs').exists()
    audit_path = correction.apply(root, p, a, 'agent:test', True)
    after, body = cm.parse_markdown(path)
    expected = copy.deepcopy(before)
    expected['findings'][0]['source_passages'] = json.loads(p.read_text())['proposed']
    edit = after['findings'][0]['edits'].pop()
    assert after == expected and body == 'Original body.\n'
    assert edit['original_passages'] == before['findings'][0]['source_passages']
    assert edit['by'] == 'agent:test' and edit['scientific_approval'] is False
    audit = json.loads(Path(audit_path).read_text())
    assert audit['proposal']['original_full_record_text'] == raw
    assert audit['authorization'] == json.loads(a.read_text())
    journal, = (root / 'logs/promotion_transactions').glob('*.json')
    assert json.loads(journal.read_text())['done'] is True
    assert not list((root / 'drafts/_review').glob('*.json'))


@pytest.mark.parametrize('damage', ['canonical', 'pdf', 'authorization', 'proposal', 'passage', 'metadata', 'indices', 'pending'])
def test_mismatches_refuse_before_canonical_or_audit_write(case, damage):
    root, p, a, path, pdf, fm = case
    if damage == 'canonical': path.write_text(path.read_text() + 'New unrelated work.\n')
    elif damage == 'pdf': pdf.write_bytes(pdf.read_bytes() + b'changed')
    elif damage == 'authorization':
        auth = json.loads(a.read_text()); auth['scientific_approval'] = True; a.write_text(json.dumps(auth))
    elif damage == 'pending':
        pending = root / 'logs/promotion_transactions/pending.json'; pending.parent.mkdir(parents=True)
        pending.write_text('{"done":false}')
    else:
        proposal = json.loads(p.read_text())
        if damage == 'proposal': proposal['finding_id'] = 'f2'
        if damage == 'passage': proposal['proposed'][0]['quote'] = 'Fabricated passage absent from this page.'
        if damage == 'metadata': proposal['proposed'][0]['supports'] = 'claim'
        if damage == 'indices': proposal['passage_indices_zero_based'] = [0, 0]
        p.write_text(json.dumps(proposal))
        if damage != 'proposal':
            auth = json.loads(a.read_text()); auth['proposal_sha256'] = hashlib.sha256(p.read_bytes()).hexdigest(); a.write_text(json.dumps(auth))
    before = path.read_bytes()
    with pytest.raises(ValueError): correction.apply(root, p, a, 'agent:test', True)
    assert path.read_bytes() == before
    assert not (root / 'logs/source_corrections').exists()


def test_interrupted_commit_retains_audit_and_blocks_reapplication(case, monkeypatch):
    import promotion_transaction as transaction
    root, p, a, path, pdf, fm = case
    original = transaction.atomic_write
    def fail_log(target, text):
        if target.name == 'extraction_log.md': raise OSError('simulated log interruption')
        original(target, text)
    monkeypatch.setattr(transaction, 'atomic_write', fail_log)
    with pytest.raises(OSError): correction.apply(root, p, a, 'agent:test', True)
    assert len(list((root / 'logs/source_corrections').glob('*.json'))) == 1
    journal, = (root / 'logs/promotion_transactions').glob('*.json')
    assert not json.loads(journal.read_text())['done']
    with pytest.raises(ValueError, match='Pending transaction'):
        correction.apply(root, p, a, 'agent:test', True)
    monkeypatch.setattr(transaction, 'atomic_write', original)
    transaction.recover(root, journal)
    assert json.loads(journal.read_text())['done']
    assert len(cm.parse_markdown(path)[0]['findings'][0]['edits']) == 2
