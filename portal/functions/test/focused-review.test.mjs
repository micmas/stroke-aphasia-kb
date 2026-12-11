import test from 'node:test';
import assert from 'node:assert/strict';
import { approvalReadiness } from '../../web/source-resolutions.js';
import { onRequestPost } from '../api/reviews.js';

test('focused approval requires a current specific acknowledgement from an approver', () => {
 const bound={obligations:[],triage:{state:'focused_1',verified:true,blockers:[{code:'agent_authored',fingerprint:'sha256:current'}]}};
 const review={blocker_ack:{code:'agent_authored',fingerprint:'sha256:current',confirmed:true,note:'Checked page 3'}};
 assert.equal(approvalReadiness(bound,review,true).blocked,false);
 assert.equal(approvalReadiness(bound,review,false).blocked,true);
 for(const ack of [undefined,{...review.blocker_ack,code:'other'},{...review.blocker_ack,note:' '},{...review.blocker_ack,confirmed:false}]) assert.equal(approvalReadiness(bound,{blocker_ack:ack},true).blocked,true);
});

test('hosted endpoint rejects malformed acknowledgement before persistence', async () => {
 const body={kind:'verdict',id:'drafts/predictors/x.md',draft_digest:'sha256:'+'a'.repeat(64),finding_ids:['f1'],blocker_ack:{code:'agent_authored',confirmed:false,note:'Checked'}};
 const response=await onRequestPost({request:new Request('https://example.test/api/reviews',{method:'POST',body:JSON.stringify(body)}),env:{},data:{}});
 assert.equal(response.status,400);
 assert.match((await response.json()).error,/blocker_ack/);
});

import { carryOver } from '../../web/review-state.js';
import { hasReviewWork } from '../../web/work-progress.js';
test('an acknowledgement alone is saved work and never carries to a changed draft', () => {
 const saved={digest:'old',blocker_ack:{code:'agent_authored',confirmed:true,note:'Checked page 2'}};
 assert.equal(hasReviewWork(saved),true);
 const next=carryOver(saved,'new');
 assert.equal(next.setAside,true);
 assert.equal(next.review.blocker_ack,undefined);
 assert.equal(next.review.previous.blocker_ack.note,'Checked page 2');
});
