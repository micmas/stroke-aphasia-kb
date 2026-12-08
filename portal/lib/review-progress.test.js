import test from 'node:test';import assert from 'node:assert/strict';
import {progressRecords,reviewSummary,recordKey,saveProgress} from './review-progress.js';
const baseline={chapter:'aphasia',updated_at:'2026-12-02T00:00:00Z',drafts:[{id:'a',digest:'v1',findings:['f1']},{id:'b',digest:'v2',findings:['f1','f2']}],approvers:['owner'],approved_findings:7,approved_papers:2};
const record=(id='a',extra={})=>({kind:'verdict',id,reviewer:'owner',submitted:'2026-12-02T01:00:00Z',draft_digest:'v1',verdict:'approve',per_finding:[{id:'f1',verdict:'agree'}],...extra});
test('approvals remain pending, stale drafts do not count, and partial work stays in progress',()=>{
 const result=reviewSummary(baseline,[record(),record(),record('b',{draft_digest:'v2'}),record('b',{draft_digest:'stale'})]);
 assert.equal(result.approval_requested,1);assert.equal(result.in_progress,1);assert.equal(result.approved_findings,7);assert.equal(result.total_drafts,2);
 assert.ok(!JSON.stringify(result).includes('owner'));
});
test('unauthorised approvals and conflicting reviewers do not masquerade as approval',()=>{
 assert.equal(reviewSummary(baseline,[record('a',{reviewer:'other'})]).assessment_submitted,1);
 assert.equal(reviewSummary(baseline,[record(),record('a',{reviewer:'other',verdict:'reject',per_finding:[{id:'f1',verdict:'disagree'}]})]).needs_attention,1);
});
test('newer assessments replace prior choices and applied events cannot resurrect pending work',()=>{
 const old=record(),next=record('a',{submitted:'2026-12-02T02:00:00Z',verdict:'agree_defer'});
 assert.equal(reviewSummary(baseline,[old,next,old]).approval_requested,0);
 assert.equal(reviewSummary({...baseline,settled:[recordKey(old)]},[old]).awaiting_review,2);
});
test('public counts omit notes, quotes and identifiers; repeated writes are idempotent',async()=>{
 const rows=progressRecords([record('a',{notes:'SECRET',quote:'SECRET'}),{kind:'comment',text:'SECRET'}]);
 assert.ok(!JSON.stringify(rows).includes('SECRET'));
 const saved=new Map();const bucket={put:async(k,v)=>saved.set(k,v)};
 await saveProgress(bucket,rows);await saveProgress(bucket,rows);assert.equal(saved.size,1);
 assert.ok(!JSON.stringify(reviewSummary(baseline,rows)).includes('owner'));
});
test('unknown totals stay unknown, and pending screening counts deduplicate record and stage',()=>{
 const s={kind:'screen',id:'x',stage:'title_abstract',submitted:'2026-12-02',reviewer:'owner'};
 assert.equal(reviewSummary({chapter:'practice'}).total_drafts,null);
 assert.equal(reviewSummary(baseline,[s,s,{...s,reviewer:'other'}]).screening_awaiting_application,1);
});

test('successive partial assessments retain earlier finding decisions',()=>{
 const a=record('b',{draft_digest:'v2',verdict:'agree_defer'}),b=record('b',{draft_digest:'v2',submitted:'2026-12-02T02:00:00Z',verdict:'agree_defer',per_finding:[{id:'f2',verdict:'unsure'}]});
 assert.equal(reviewSummary(baseline,[a,b]).assessment_submitted,1);
});

test('published approval totals follow the baseline, not submitted requests; holds remove approvals',()=>{
 const kinds={human:3,automatic:4,unreported:0,private_reviewer:'SECRET'};
 const result=reviewSummary({...baseline,approved_by_kind:kinds},[record()]);
 assert.deepEqual(result.approved_by_kind,{human:3,automatic:4,unreported:0});
 assert.equal(result.approved_findings,7);
 assert.equal(result.approval_requested,1);
 assert.ok(!JSON.stringify(result).includes('SECRET'));
 const held=reviewSummary({...baseline,approved_findings:6,approved_by_kind:{human:3,automatic:3,unreported:0}});
 assert.equal(held.approved_by_kind.automatic,3);
 assert.equal(reviewSummary(baseline).approved_by_kind,null);
});
