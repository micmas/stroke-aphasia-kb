import test from 'node:test';import assert from 'node:assert/strict';
import {loadChapterDrafts} from '../../portal/web/chapter-drafts.js';
import {rankChapterPapers,rankPapers,chapterTopics} from '../../portal/web/review-priority.js';
import {approvalReadiness} from '../../portal/web/source-resolutions.js';
test('chapter packets populate the existing reviewer schema without altering original proposals',async()=>{
 const packet={schema:'shared-review-v1',chapter:'dysphagia',paper:{citation:'@DYS_x',title:'FEES study',pdf:'/private.pdf',sha256:'hash'},findings:[{id:'U001',source_path:'p',source_status:'in_review'}],bindings:{p:{digest:'digest'}}};
 const before=JSON.stringify(packet);const result=await loadChapterDrafts({papers:[{packet:'/reviewer.json'}]},async()=>packet);
 assert.equal(result.kb.citations['@DYS_x'],'FEES study');assert.equal(result.papers['@DYS_x'].annotated,'/private.pdf');assert.equal(result.bindings.p.digest,'digest');assert.equal(JSON.stringify(packet),before);
});
test('Aphasia ranking is unchanged; Dysphagia uses swallowing topics with synthesis separate',()=>{
 const drafts=[{citation:'@a',findings:[{target:'swallowing',claim:'FEES result'}]},{citation:'@b',findings:[{target:'swallowing',claim:'stimulation'}]}],titles={'@a':'Stroke FEES study','@b':'Stimulation systematic review'};
 assert.deepEqual(rankChapterPapers(drafts,titles),rankPapers(drafts,titles));
 assert.equal(rankChapterPapers(drafts,titles,'priority','synthesis','dysphagia')[0].citation,'@b');
 assert.ok(chapterTopics('dysphagia').some(t=>t.id==='swallowing'));assert.ok(!chapterTopics('dysphagia').some(t=>t.id==='language'));
});
test('source-bound approval requires passage checks and an approver in the shared renderer',()=>{
 const binding={approval_requires_passages:true,passage_counts:{U001:1},obligations:[]},review={marks:[],findings:{U001:{passages:{}}}};
 assert.equal(approvalReadiness(binding,review,true).blocked,true);review.findings.U001.passages[0]='fine';assert.equal(approvalReadiness(binding,review,true).blocked,false);assert.equal(approvalReadiness(binding,review,false).blocked,true);
});
