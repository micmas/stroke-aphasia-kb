import test from 'node:test';import assert from 'node:assert/strict';
import {workProgress,readWorkProgress} from './work-progress.js';
import {reviewSummary} from './review-progress.js';
import {hasReviewWork,progressMarker} from '../web/work-progress.js';
const digest='sha256:'+'a'.repeat(64),client='aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa';
const request=work=>new Request('https://review.example/api/work-progress',{method:'POST',headers:{Origin:'https://review.example'},body:JSON.stringify({client,work})});
test('browser progress counts without submitting a verdict or retaining review text',async()=>{
 const objects=new Map(),bucket={put:async(k,v)=>objects.set(k,v),get:async k=>({json:async()=>JSON.parse(objects.get(k))}),list:async()=>({objects:[...objects.keys()].map(key=>({key}))})};
 const response=await workProgress(request([{id:'drafts/a.md',digest,active:true,quote:'PRIVATE'}]),bucket,{email:'reviewer@example.com'});
 assert.equal(response.status,200);assert.ok(![...objects.values()].join('').includes('PRIVATE'));
 const baseline={drafts:[{id:'drafts/a.md',digest,findings:['f1']}],approvers:['reviewer@example.com']};
 let summary=reviewSummary(baseline,await readWorkProgress(bucket));assert.equal(summary.in_progress,1);assert.equal(summary.approval_requested,0);
 await workProgress(request([{id:'drafts/a.md',digest,active:false}]),bucket,{email:'reviewer@example.com'});
 assert.equal(reviewSummary(baseline,await readWorkProgress(bucket)).in_progress,0);
 assert.equal(objects.size,1);
});
test('unauthenticated, cross-origin and malformed markers cannot write',async()=>{
 let writes=0;const bucket={put:async()=>writes++};
 assert.equal((await workProgress(request([]),bucket,null)).status,401);
 assert.equal((await workProgress(new Request('https://review.example/api/work-progress',{method:'POST'}),bucket,{email:'x'})).status,403);
 assert.equal((await workProgress(request([{id:'x',digest:'bad',active:true}]),bucket,{email:'x'})).status,400);assert.equal(writes,0);
});
test('opening an empty form is not work; checks, corrections and resolutions are',()=>{
 assert.equal(hasReviewWork({findings:{f1:{verdict:'',passages:{},edits:{}}}}),false);
 for(const r of [{findings:{f1:{passages:{0:'fine'}}}},{findings:{f1:{passageEdits:{0:{quote:'text'}}}}},{resolutions:{r1:{note:'checked'}}}])assert.equal(hasReviewWork(r),true);
});
test('stale browser work cannot mark a changed draft reviewed',()=>{
 const result=reviewSummary({drafts:[{id:'a',digest,findings:['f1']}]},[{kind:'work',id:'a',reviewer:'x',draft_digest:'old',active:true}]);assert.equal(result.awaiting_review,1);assert.equal(result.in_progress,0);assert.equal(result.outdated_browser_work,1);
});

test('retained work from an older version is reported separately, never as current work',()=>{
 const old={digest:'old',findings:{f1:{passages:{0:'fine'}}}};
 assert.deepEqual(progressMarker('a',{digest,previous:old}),{id:'a',digest:'old',active:true});
 assert.deepEqual(progressMarker('a',{digest}),{id:'a',digest,active:false});
});
