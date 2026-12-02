import test from 'node:test';
import assert from 'node:assert/strict';
import { claimRequirements, clinicalClaimProblems } from '../../web/clinical-claim.js';
import { approvalReadiness } from '../../web/source-resolutions.js';
import { validateReview } from '../../lib/draft-reviews.js';

const f={id:'U001',source_kind:'proposal',source_id:'Real rTMS',target:'residue',claim:'Real rTMS → residue',proposal_origin:'current_study',source_passages:[{page:1,quote:'Source'}]};
const bound=()=>({digest:'d',obligations:['interpretation'],clinical_claim_requirements:{U001:claimRequirements(f)}});
const review=()=>({digest:'d',verdict:'approve',marks:[],resolutions:{interpretation:{confirmed:true,note:'Checked source'}},findings:{U001:{verdict:'agree',edits:{},passages:{0:'fine'}}}});
test('checked passages and resolved flags do not approve a label pair, including legacy packets',()=>{
  const r=review(),b=bound();
  assert.equal(approvalReadiness(b,r,true).blocked,true);
  assert.match(validateReview(r,f,b,true),/result sentence/);
  r.findings.U001.edits.claim='In this uncontrolled study, participants had lower residue scores after treatment; the effect size was not reported.';
  assert.equal(approvalReadiness(b,r,true).blocked,false);
  assert.equal(validateReview(r,f,b,true),null);
});
test('a fluent edit cannot reattribute a cited study as primary evidence',()=>{
  const secondary={...f,proposal_origin:'prior_study'},b=bound(),r=review();
  b.clinical_claim_requirements.U001=claimRequirements(secondary);
  r.findings.U001.edits.claim='Participants had lower residue scores after five days of stimulation.';
  assert.match(clinicalClaimProblems(b,r)[0],/cited-study/);
  assert.match(validateReview(r,secondary,b,true),/cited-study/);
  r.verdict='agree_defer';assert.equal(validateReview(r,secondary,b,true),null);
});
test('ordinary Aphasia bindings do not acquire a new requirement',()=>{
  assert.equal(claimRequirements({source_kind:'region'}),null);
  assert.deepEqual(clinicalClaimProblems({},review()),[]);
});
test('a fluent rewrite cannot hide multiple outcomes or a methodological endpoint',()=>{
  for (const target of ['PAS scores, PR scores, and MSS scores', 'laryngeal elevation and tongue base retraction', 'allocation concealment and selective reporting']) {
    const candidate={...f,target},r=review();
    r.findings.U001.edits.claim='This is now written as a complete sentence with sufficient words.';
    r.findings.U001.edits.target='PAS';
    assert.ok(validateReview(r,candidate,bound(),true));
    r.verdict='agree_defer';assert.equal(validateReview(r,candidate,bound(),true),null);
  }
});

test('an examination modality does not become a second endpoint',()=>{
  assert.deepEqual(claimRequirements({...f,target:'PAS score on VFSS'}).holds,[]);
});

test('sample placeholders and separate comparisons cannot be approved by fluent edits',()=>{
  for (const candidate of [{...f,target:'Outcome requires source review'}, {...f,source_id:'infratentorial vs supratentorial, PAS > 5 vs <= 5'}]) {
    const r=review();r.findings.U001.edits.claim='Ninety four patients were included in the final analysis.';
    assert.ok(validateReview(r,candidate,bound(),true));
  }
});

test('claim edits cannot hide bundled outcomes behind one endpoint label',()=>{
  const r=review();r.findings.U001.edits.claim='PR scores, PAS scores and Murray secretion scores were higher in this group.';
  assert.match(validateReview(r,f,bound(),true),/combines outcomes/);
});

test('a reviewer can repair sentence scope when the underlying candidate is one result',()=>{
  const candidate={...f,claim:'PR scores, PAS scores and MSS scores were higher in this group.',clinical_holds:[{id:'statement_scope',note:'Repair the sentence'}]},r=review(),b=bound();
  assert.match(validateReview(r,candidate,b,true),/combines outcomes/);
  r.findings.U001.edits.claim='Participants had lower residue scores after treatment; no comparison group was available.';
  assert.equal(validateReview(r,candidate,b,true),null);
});

test('sample age is context but age predicting dysphagia remains reviewable',()=>{
  assert.ok(claimRequirements({...f,target:'mean age (±SD)'}).holds.length);
  assert.deepEqual(claimRequirements({...f,source_id:'age',target:'dysphagia'}).holds,[]);
});
