import test from 'node:test';
import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import {readFileSync} from 'node:fs';
import {draftReviews} from '../../lib/draft-reviews.js';
import {flushSubmissions} from '../../lib/chapter-submissions.js';
const path='dysphagia/DYS_0000000000000000/U001',digest='a'.repeat(64);
const finding={id:'U001',source_path:path,source_passages:[{page:1,quote:'Observed outcome.'}],claim:'In participants the measured outcome decreased after treatment.'};
const binding={digest,findings:['U001'],obligations:['table']};
function fixture(){
 const db=new DatabaseSync(':memory:');db.exec(readFileSync(new URL('../../../deployment/dysphagia-review/draft-reviews.sql',import.meta.url),'utf8'));
 const wrap=(sql,args=[])=>({bind:(...args)=>wrap(sql,args),all:async()=>({results:db.prepare(sql).all(...args)}),first:async()=>db.prepare(sql).get(...args),run:async()=>({meta:db.prepare(sql).run(...args)})});
 const env={SCREENING:{prepare:sql=>wrap(sql),batch:async stmts=>{db.exec('BEGIN');try{const out=[];for(const s of stmts)out.push(await s.run());db.exec('COMMIT');return out;}catch(e){db.exec('ROLLBACK');throw e;}}},REVIEW_APPROVERS:'reviewer@example.org',ASSETS:{fetch:async()=>Response.json({packets:[{findings:[finding],bindings:{[path]:binding}}]})}};
 const review={digest,verdict:'agree_defer',rationale:'Continue source checking',marks:[],findings:{U001:{verdict:'agree',passages:{0:'fine'}}},resolutions:{}};
 return {env,db,review};
}
const request=(review,revision=0,submit=true)=>new Request('https://review.example/api/draft-reviews',{method:'POST',headers:{Origin:'https://review.example'},body:JSON.stringify({path,revision,review,submit})});
const reviewer={email:'reviewer@example.org',name:'Reviewer'};
test('submission survives GitHub downtime, retries once, and conflicting save creates no extra event',async()=>{
 const {env,db,review}=fixture();
 const response=await draftReviews(request(review),env,reviewer);assert.equal(response.status,200);
 const saved=await response.json();assert.equal(saved.published,false);assert.ok(saved.submission.last_error);
 assert.equal(db.prepare('SELECT count(*) n FROM chapter_review_outbox').get().n,1);
 assert.equal((await draftReviews(request(review),env,reviewer)).status,409);
 assert.equal(db.prepare('SELECT count(*) n FROM draft_review_events').get().n,1);
 const old=global.fetch;let puts=0;env.GITHUB_TOKEN='test';env.GITHUB_REPO='test/repo';
 global.fetch=async(url,options)=>{if(options?.method==='PUT'){puts++;return Response.json({commit:{sha:'commit'}});}return new Response('',{status:404});};
 try{await flushSubmissions(env);await flushSubmissions(env);}finally{global.fetch=old;}
 assert.equal(puts,1);assert.ok(db.prepare('SELECT receipt FROM chapter_review_outbox').get().receipt);db.close();
});
test('stale source and incomplete approval never reach either save or outbox',async()=>{
 const {env,db,review}=fixture();
 assert.equal((await draftReviews(request({...review,digest:'b'.repeat(64)}),env,reviewer)).status,409);
 assert.equal((await draftReviews(request({...review,verdict:'approve'}),env,reviewer)).status,400);
 assert.equal(db.prepare('SELECT count(*) n FROM draft_review_state').get().n,0);db.close();
});
test('save without submission is private and does not create an approval request',async()=>{
 const {env,db,review}=fixture();assert.equal((await draftReviews(request(review,0,false),env,reviewer)).status,200);
 assert.equal(db.prepare('SELECT count(*) n FROM chapter_review_outbox').get().n,0);db.close();
});
test('network interruption after GitHub commit retries without a duplicate write',async()=>{
 const {env,db,review}=fixture();await draftReviews(request(review),env,reviewer);
 const old=global.fetch;let puts=0,committed=false;env.GITHUB_TOKEN='test';env.GITHUB_REPO='test/repo';
 global.fetch=async(url,options)=>{if(options?.method==='PUT'){puts++;committed=true;throw Error('connection lost');}return committed&&url.includes('/inbox/')?Response.json({sha:'blob'}):new Response('',{status:404});};
 try{await flushSubmissions(env);await flushSubmissions(env);}finally{global.fetch=old;}
 assert.equal(puts,1);assert.ok(db.prepare('SELECT receipt FROM chapter_review_outbox').get().receipt);db.close();
});
