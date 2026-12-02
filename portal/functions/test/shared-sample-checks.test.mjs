import { savePassageCorrection } from '../../web/passage-edits.js';
import test from 'node:test';
import assert from 'node:assert/strict';
import { sampleCheckKey, setPassageCheck, applySharedSampleChecks, passageCheckSources, restorePassageChecks } from '../../web/shared-sample-checks.js';
import { freshReview, carryOver } from '../../web/review-state.js';

const context = { reviewer: 'reviewer@example.org', digest: 'sha256:one', pdfFingerprint: 'a'.repeat(16) };
const finding = id => ({ id, sample: { n: 25, population: 'chronic stroke aphasia' },
  outcome_timing: { type: 'baseline' }, source_passages: [
    { supports: 'sample', quote: 'Twenty-five people with chronic stroke aphasia participated.', page: 2, section: 'Participants' },
    { supports: 'claim', quote: 'Naming was associated with the measure.', page: 5 } ] });
const draft = (path = 'drafts/test.md') => ({ path, citation: '@Paper2026', findings: [1, 2, 3, 4, 5].map(i => finding('f' + i)) });
function setup() {
  const d = draft(), r = freshReview(context.digest), cache = { checks: {} };
  setPassageCheck(d, d.findings[0], 0, r, cache, context, 'fine', '2026-11-30T04:00:00Z');
  return { d, r, cache };
}

test('one direct sample check covers five identical findings without approving any', () => {
  const { d, r, cache } = setup();
  assert.equal(applySharedSampleChecks(d, r, cache, context), true);
  for (const f of d.findings) {
    assert.equal(r.findings[f.id].passages['0'], 'fine');
    assert.equal(r.findings[f.id].passages['1'], undefined);
    assert.equal(r.findings[f.id].verdict, '');
  }
  assert.equal(r.verdict, '');
  assert.equal(r.findings.f1.sampleCheckSources['0'].mode, 'direct');
  assert.equal(r.findings.f5.sampleCheckSources['0'].mode, 'reused');
  assert.equal(applySharedSampleChecks(d, r, cache, context), false);
});

test('the same reviewer can reuse a check across drafts and after sending the original', () => {
  const { cache } = setup();
  const d = draft('drafts/another.md'), r = freshReview('sha256:two');
  applySharedSampleChecks(d, r, cache, { ...context, digest: 'sha256:two' });
  assert.equal(r.findings.f1.passages['0'], 'fine');
  const sources = passageCheckSources(r.findings.f1);
  assert.equal(sources['0'].source.draft, 'drafts/test.md');
  assert.equal(sources['0'].checked_by, context.reviewer);
  assert.equal(sources['0'].checked_at, '2026-11-30T04:00:00Z');
  assert.equal(sources['0'].kind, 'shared_sample_check');
  assert.equal(sources['0'].key, undefined); // large local identity is not sent as audit metadata
});

for (const [name, alter] of [
  ['different sample size', f => { f.sample.n = 18; }],
  ['different subgroup', f => { f.subgroup = 'treatment responders'; }],
  ['different analysis denominator', f => { f.lesion_mapping = { n_analysed: 14 }; }],
  ['different follow-up', f => { f.outcome_timing = { type: 'follow_up' }; }],
  ['different quotation', f => { f.source_passages[0].quote += ' A subgroup was analysed.'; }],
  ['different page', f => { f.source_passages[0].page = 3; }],
  ['non-sample passage', f => { f.source_passages[0].supports = 'method'; }],
  ['missing sample', f => { delete f.sample; }],
]) test(name + ' keeps source verification separate from applicability', () => {
  const { d, r, cache } = setup();
  alter(d.findings[1]);
  applySharedSampleChecks(d, r, cache, context);
  const sameText = !['different quotation','different page'].includes(name);
  assert.equal(r.findings.f2.passages['0'], sameText ? 'fine' : undefined);
  if(sameText) { assert.equal(r.findings.f2.sampleCheckSources[0].mode,'source_only'); assert.equal(r.findings.f2.verdict,''); }
});

test('different paper, reviewer or PDF version cannot inherit a check', () => {
  for (const change of ['paper', 'reviewer', 'pdf']) {
    const { d, cache } = setup(), r = freshReview(context.digest), ctx = { ...context };
    if (change === 'paper') d.citation = '@Other2026';
    if (change === 'reviewer') ctx.reviewer = 'another@example.org';
    if (change === 'pdf') ctx.pdfFingerprint = 'b'.repeat(16);
    applySharedSampleChecks(d, r, cache, ctx);
    assert.equal(r.findings.f1.passages['0'], undefined);
  }
});

test('unknown PDF allows reuse within the exact draft but not across drafts', () => {
  const d = draft(), r = freshReview(context.digest), cache = {}, ctx = { ...context, pdfFingerprint: null };
  setPassageCheck(d, d.findings[0], 0, r, cache, ctx, 'fine');
  applySharedSampleChecks(d, r, cache, ctx);
  assert.equal(r.findings.f2.passages['0'], 'fine');
  const other = freshReview(context.digest);
  applySharedSampleChecks(draft('drafts/other.md'), other, cache, ctx);
  assert.equal(other.findings.f1.passages['0'], undefined);
});

test('explicit concerns and cleared checks are preserved; revocation removes reused checks', () => {
  const { d, r, cache } = setup();
  applySharedSampleChecks(d, r, cache, context);
  setPassageCheck(d, d.findings[1], 0, r, cache, context, 'does_not_support');
  applySharedSampleChecks(d, r, cache, context);
  assert.equal(r.findings.f2.passages['0'], 'does_not_support');
  assert.equal(r.findings.f3.passages['0'], undefined);
  setPassageCheck(d, d.findings[0], 0, r, cache, context, 'fine');
  applySharedSampleChecks(d, r, cache, context);
  assert.equal(r.findings.f2.passages['0'], 'does_not_support');
  assert.equal(r.findings.f3.passages['0'], 'fine');
  setPassageCheck(d, d.findings[2], 0, r, cache, context, '');
  applySharedSampleChecks(d, r, cache, context);
  assert.equal(r.findings.f3.passages['0'], undefined);
  assert.equal(r.findings.f4.passages['0'], undefined);
});

test('changed scope retains source-only verification; changed PDF removes checks', () => {
  const { d, r, cache } = setup();
  applySharedSampleChecks(d, r, cache, context);
  d.findings[1].sample.n = 22;
  r.findings.f3.edits.claim = 'A different subgroup';
  applySharedSampleChecks(d, r, cache, context);
  assert.equal(r.findings.f2.passages['0'], 'fine');
  assert.equal(r.findings.f3.passages['0'], 'fine');
  assert.equal(r.findings.f2.sampleCheckSources[0].mode, 'source_only');
  assert.equal(r.findings.f3.sampleCheckSources[0].mode, 'source_only');
  applySharedSampleChecks(d, r, cache, { ...context, pdfFingerprint: 'b'.repeat(16) });
  assert.equal(r.findings.f1.passages['0'], undefined);
  assert.deepEqual(passageCheckSources(r.findings.f1), {});
});

test('new draft version can reuse unchanged sample evidence, but never a finding verdict', () => {
  const { d, r, cache } = setup();
  r.findings.f1.verdict = 'agree'; r.verdict = 'approve';
  const next = carryOver(r, 'sha256:new').review;
  applySharedSampleChecks(d, next, cache, { ...context, digest: 'sha256:new' });
  assert.equal(next.findings.f1.passages['0'], 'fine');
  assert.equal(next.findings.f1.verdict, '');
  assert.equal(next.verdict, '');
});

test('identity is stable across object key order and quote line wrapping, not invented equivalence', () => {
  const d = draft(), f = finding('different');
  f.sample = { population: 'chronic stroke aphasia', n: 25 };
  f.source_passages[0].quote = f.source_passages[0].quote.replace('people with', 'people\nwith');
  assert.equal(sampleCheckKey(d, f, f.source_passages[0], {}, context),
    sampleCheckKey(d, d.findings[0], d.findings[0].source_passages[0], {}, context));
});

test('a corrected passage is checked and carries its exact text to another draft', () => {
  const { d,r,cache } = setup();
  savePassageCorrection(d.findings[0],0,r.findings.f1,'Twenty-five participants.',3);
  setPassageCheck(d,d.findings[0],0,r,cache,context,'fine');
  const other=draft('drafts/other.md'), review=freshReview(context.digest);
  applySharedSampleChecks(other,review,cache,context);
  assert.deepEqual(review.findings.f1.passageEdits[0],{quote:'Twenty-five participants.',page:3});
  assert.equal(review.findings.f1.passages[0],'fine');
  assert.equal(review.findings.f1.verdict,'');
  setPassageCheck(other,other.findings[0],0,review,cache,context,'unsure');
  applySharedSampleChecks(d,r,cache,context);
  assert.equal(r.findings.f1.passages[0],undefined);
});
test('non-sample checks distinguish identical claims from source-only verification', () => {
  const d=draft(),r=freshReview(context.digest),cache={};
  d.findings.forEach(f=>{f.claim='Naming association';f.target='naming';});
  setPassageCheck(d,d.findings[0],1,r,cache,context,'fine');
  d.findings[2].claim='Different conclusion';
  applySharedSampleChecks(d,r,cache,context);
  assert.equal(r.findings.f2.passages[1],'fine');
  assert.equal(r.findings.f3.passages[1],'fine');
  assert.equal(r.findings.f3.sampleCheckSources[1].mode,'source_only');
  assert.equal(r.findings.f3.verdict,'');
});
test('a conflicting local correction is never replaced by a shared correction', () => {
  const {d,r,cache}=setup();
  savePassageCorrection(d.findings[0],0,r.findings.f1,'Shared correction',2);
  setPassageCheck(d,d.findings[0],0,r,cache,context,'fine');
  const other=draft('other'), review=freshReview(context.digest);
  review.findings.f1={...r.findings.f1,passageEdits:{0:{quote:'Local correction',page:2}},sampleCheckSources:{}};
  applySharedSampleChecks(other,review,cache,context);
  assert.equal(review.findings.f1.passageEdits[0].quote,'Local correction');
});
test('submitted corrections restore only for the same reviewer and exact source version',()=>{
 const d=draft(),f=d.findings[0],cache={};
 const base={id:d.path,reviewer:context.reviewer,submitted:'2026-12-02T01:00:00Z'};
 const records=[{...base,kind:'edit',finding:f.id,passages_edited:[{index:0,old:f.source_passages[0],new:{quote:'Corrected text',page:2}}]},
 {...base,kind:'verdict',draft_digest:context.digest,per_finding:[{id:f.id,passages:{}}]}];
 restorePassageChecks([d],{[d.path]:{digest:context.digest}},records,cache,()=>context);
 const r=freshReview(context.digest);applySharedSampleChecks(d,r,cache,context);
 assert.equal(r.findings.f1.passageEdits[0].quote,'Corrected text');
 const stale={};restorePassageChecks([d],{[d.path]:{digest:'new'}},records,stale,()=>context);assert.deepEqual(stale,{});
 setPassageCheck(d,f,0,r,cache,context,'unsure');
 restorePassageChecks([d],{[d.path]:{digest:context.digest}},records,cache,()=>context);
 assert.equal(Object.keys(cache.checks).length,0);
});

test('a saved concern in this draft wins over another drafts positive source check',()=>{
 const d=draft(),other=draft('other'),f=d.findings[0],cache={};
 const records=[{kind:'verdict',id:d.path,reviewer:context.reviewer,submitted:'2026-12-02T01:00:00Z',draft_digest:context.digest,per_finding:[{id:f.id,passages:{0:'not_in_paper'}}]}];
 const r=freshReview(context.digest);setPassageCheck(other,other.findings[0],0,r,cache,context,'fine');
 restorePassageChecks([d],{[d.path]:{digest:context.digest}},records,cache,()=>context);
 const reopened=freshReview(context.digest);applySharedSampleChecks(d,reopened,cache,context);
 assert.equal(reopened.findings.f1.passages[0],'not_in_paper');
 setPassageCheck(d,f,0,reopened,cache,context,'fine');applySharedSampleChecks(d,reopened,cache,context);
 assert.equal(reopened.findings.f1.passages[0],'fine');
});
