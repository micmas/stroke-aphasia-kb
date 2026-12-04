import test from 'node:test';import assert from 'node:assert/strict';
import {summarise,chapterProgress} from './chapter-progress.js';
const row=(id,decision,reason='')=>({record_id:id,value:JSON.stringify({decision,reason,notes:'PRIVATE',reviewer:'PRIVATE'})});
test('aggregate counts deduplicate reviewers and retain disagreement',()=>{
 const result=summarise([row('a','include'),row('a','include'),row('b','include'),row('b','exclude'),row('c','pending'),row('d','exclude','wrong_population')]);
 assert.deepEqual(result,{screened:3,include:1,exclude:1,unsure:1,conflicts:1,reasons:{wrong_population:1}});assert.ok(!JSON.stringify(result).includes('PRIVATE'));
});
test('current title/abstract exclusion removes stale full-text inclusion; review aids never imply approval',async()=>{
 const db={prepare:s=>s,batch:async()=>[{results:[row('a','exclude'),row('b','include')]},{results:[row('a','include'),row('b','include')]}]};
 const result=await chapterProgress(db,{get:async()=>({json:async()=>({papers:[{id:'a'},{id:'a'},{id:'b'}],updated_at:'today'})})},'dysphagia');
 assert.equal(result.full_text.include,1);assert.equal(result.review_aids,2);assert.equal(result.approved_findings,null);
});

test('retrieval follows Aphasia: sought includes pending; assessed excludes unsure and not retrieved',async()=>{
 const ids=['included','excluded','missing','waiting','unsure','conflict'];
 const db={prepare:s=>s,batch:async()=>[{results:ids.map(id=>row(id,'include'))},{results:[row('included','include'),row('included','include'),row('excluded','exclude','wrong_population'),row('missing','exclude','not_retrieved'),row('unsure','unsure'),row('conflict','include'),row('conflict','exclude','not_retrieved'),row('ineligible','include')]}]};
 const r=await chapterProgress(db,{get:async()=>null},'dysphagia');
 assert.deepEqual(r.retrieval,{sought:6,not_retrieved:1,assessed:2,awaiting_full_text:1,unsure_full_text:2});
 assert.equal(r.full_text.exclude,1);assert.equal(r.full_text.conflicts,1);
 assert.equal(r.retrieval.sought,r.retrieval.not_retrieved+r.retrieval.assessed+r.retrieval.awaiting_full_text+r.retrieval.unsure_full_text);
});
