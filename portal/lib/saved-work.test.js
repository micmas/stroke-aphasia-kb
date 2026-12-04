import test from 'node:test';import assert from 'node:assert/strict';
import {savedWork} from './saved-work.js';import {readWorkProgress} from './work-progress.js';import {reviewSummary} from './review-progress.js';
const digest='sha256:'+'a'.repeat(64),review={digest,verdict:'approve',findings:{f:{verdict:'agree',passageEdits:{0:{quote:'private correction'}}}}};
function bucket(){const rows=new Map();return {rows,get:async k=>rows.has(k)?{etag:rows.get(k),json:async()=>JSON.parse(rows.get(k))}:null,list:async({prefix})=>({objects:[...rows.keys()].filter(k=>k.startsWith(prefix)).map(key=>({key}))}),put:async(k,v,o)=>{if(o?.onlyIf?.etagMatches&&rows.get(k)!==o.onlyIf.etagMatches)return null;if(o?.onlyIf?.etagDoesNotMatch==='*'&&rows.has(k))return null;rows.set(k,v);return {etag:v};}};}
const req=body=>new Request('https://review.example/api/saved-work',body?{method:'POST',headers:{Origin:'https://review.example'},body:JSON.stringify(body)}:{});
test('full private work survives reload, stays reviewer-specific and is never an approval',async()=>{
 const b=bucket(),who={email:'one@example.com'};
 const response=await savedWork(req({id:'drafts/a.md',review}),b,who);assert.equal(response.status,200);const saved=await response.json();
 assert.deepEqual((await (await savedWork(req(),b,who)).json()).work['drafts/a.md'].review,review);
 assert.deepEqual((await (await savedWork(req(),b,{email:'two@example.com'})).json()).work,{});
 const markers=await readWorkProgress(b);assert.ok(!JSON.stringify(markers).includes('private correction'));
 const summary=reviewSummary({drafts:[{id:'drafts/a.md',digest,findings:['f']}],approvers:[who.email]},markers);assert.equal(summary.in_progress,1);assert.equal(summary.approval_requested,0);
 assert.equal((await savedWork(req({id:'drafts/a.md',review}),b,who)).status,409);
 assert.equal((await savedWork(req({id:'drafts/a.md',review,revision:saved.revision,submitted:true}),b,who)).status,200);
 assert.equal((await readWorkProgress(b)).length,0);
});
test('central save rejects unauthenticated and cross-origin writes',async()=>{
 const b=bucket();assert.equal((await savedWork(req(),b,null)).status,401);
 assert.equal((await savedWork(new Request('https://review.example/api/saved-work',{method:'POST',body:'{}'}),b,{email:'x'})).status,403);assert.equal(b.rows.size,0);
});
