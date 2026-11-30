import test from 'node:test';
import assert from 'node:assert/strict';
import { savePassageCorrection, correctedPassage, passageEditsPayload, hasFindingEdits } from '../../web/passage-edits.js';
import { sampleCheckKey } from '../../web/shared-sample-checks.js';
import { approvalReadiness, selectedResolutions } from '../../web/source-resolutions.js';

const finding = () => ({ id: 'f1', sample: { n: 36 }, source_passages: [
  { quote: 'In clusion criteria. H.', page: 2, supports: 'sample', section: 'Original source P2' },
  { quote: 'Journal header 3 (Swinburn et al., 2004);', page: 3, supports: 'sample', section: 'Original source P3' }] });
const review = () => ({ edits: {}, added: [], passages: { 0: 'fine', 1: 'truncated' }, sampleCheckSources: { 0: { mode: 'reused' } } });

test('quote correction preserves page fragments and original evidence, clearing only its old check', () => {
  const f = finding(), fr = review();
  savePassageCorrection(f, 0, fr, 'Inclusion criteria.', 2);
  assert.equal(correctedPassage(f, 0, fr).quote, 'Inclusion criteria.');
  assert.equal(f.source_passages[0].quote, 'In clusion criteria. H.');
  assert.equal(fr.passages[0], undefined);
  assert.equal(fr.passages[1], 'truncated');
  assert.equal(fr.sampleCheckSources[0], undefined);
  assert.equal(hasFindingEdits(fr), true);
  const payload = passageEditsPayload(f, fr);
  assert.equal(payload[0].old, f.source_passages[0]);
  assert.equal(payload[0].new.section, 'Original source P2');
  assert.equal(payload[0].index, 0);
});

test('undo removes the correction without reinstating an old check', () => {
  const f = finding(), fr = review();
  savePassageCorrection(f, 0, fr, 'Inclusion criteria.', 2);
  savePassageCorrection(f, 0, fr, f.source_passages[0].quote, 2);
  assert.equal(hasFindingEdits(fr), false);
  assert.deepEqual(passageEditsPayload(f, fr), []);
  assert.equal(fr.passages[0], undefined);
});

test('invalid corrections do not modify the review', () => {
  for (const [quote, page] of [['', 2], ['text', 0], ['text', 2.5], ['text', NaN]]) {
    const fr = review(), before = JSON.stringify(fr);
    assert.throws(() => savePassageCorrection(finding(), 0, fr, quote, page));
    assert.equal(JSON.stringify(fr), before);
  }
});

test('pending quote corrections cannot inherit a sample check for original text', () => {
  const f = finding(), fr = review();
  savePassageCorrection(f, 0, fr, 'Inclusion criteria.', 2);
  assert.equal(sampleCheckKey({ citation: '@Paper', path: 'drafts/a.md' }, f, f.source_passages[0], fr,
    { reviewer: 'a@example.org', digest: 'one', pdfFingerprint: 'a'.repeat(16) }), null);
});

test('all source checks need explicit confirmation, notes and an authorised reviewer', () => {
  const bound = { obligations: ['m1', 'm2'] };
  const r = { resolutions: { m1: { confirmed: true, note: 'Checked page 2.' }, m2: { confirmed: true, note: '' } } };
  assert.equal(approvalReadiness(bound, r, true).blocked, true);
  r.resolutions.m2.note = 'Checked page 3.';
  assert.equal(approvalReadiness(bound, r, true).blocked, false);
  assert.equal(approvalReadiness(bound, r, false).blocked, true);
  assert.deepEqual(selectedResolutions(bound, r).map(x => x.id), ['m1', 'm2']);
  r.resolutions_sent = true;
  assert.equal(approvalReadiness(bound, r, true).blocked, false);
  r.marks = [{ quote: 'New concern' }];
  assert.equal(approvalReadiness(bound, r, true).blocked, true);
});
