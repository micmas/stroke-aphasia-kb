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
