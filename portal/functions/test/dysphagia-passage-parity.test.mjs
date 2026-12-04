import test from 'node:test';
import assert from 'node:assert/strict';
import {loadChapterDrafts} from '../../web/chapter-drafts.js';
import {chapterPassageReviews} from '../../web/chapter-passage-reviews.js';
import {savePassageCorrection} from '../../web/passage-edits.js';
import {restorePassageChecks,applySharedSampleChecks} from '../../web/shared-sample-checks.js';
import {freshReview} from '../../web/review-state.js';
import {validateReview} from '../../lib/draft-reviews.js';

test('Dysphagia corrections remain checked and restore across drafts from central work without transferring approval',async()=>{
 const digest='a'.repeat(64),pdf='b'.repeat(64),citation='@DYS_0123456789abcdef';
 const findings=['U001','U002'].map(id=>({id,citation,claim:'An unapproved result',source_path:`dysphagia/DYS_0123456789abcdef/${id}`,source_status:'in_review',source_passages:[{quote:'Original passage with a header.',page:2,supports:'claim'}]}));
 const packet={schema:'shared-review-v1',chapter:'dysphagia',paper:{citation,title:'Paper',pdf:'/original.pdf',sha256:pdf},findings,bindings:Object.fromEntries(findings.map(f=>[f.source_path,{digest,obligations:[]}]))};
 const loaded=await loadChapterDrafts({library:'/library'},async()=>({packets:[packet]}));
 const drafts=loaded.kb.findings.map(f=>({path:f.source_path,citation,findings:[f]})),first=drafts[0],second=drafts[1];
 const r=freshReview(digest);r.findings.U001={verdict:'agree',passages:{},edits:{},added:[]};
 savePassageCorrection(findings[0],0,r.findings.U001,'Corrected passage.',3);
 assert.equal(r.findings.U001.passages[0],'fine');
 assert.equal(validateReview(r,findings[0],loaded.bindings[first.path],false),null);
 const saved={[first.path]:{review:r,saved_at:'2026-12-04T06:00:00Z'}};
 const context=d=>({reviewer:'reviewer@example.org',digest:loaded.bindings[d.path].digest,pdfFingerprint:loaded.papers[citation].sha256});
 const cache={};restorePassageChecks(drafts,loaded.bindings,chapterPassageReviews(saved,drafts,'reviewer@example.org'),cache,context);
 const other=freshReview(digest);applySharedSampleChecks(second,other,cache,context(second));
 assert.deepEqual(other.findings.U002.passageEdits[0],{quote:'Corrected passage.',page:3});
 assert.equal(other.findings.U002.passages[0],'fine');
 assert.equal(other.findings.U002.verdict,'');assert.equal(other.verdict,'');
 const changed=freshReview(digest);applySharedSampleChecks(second,changed,cache,{...context(second),pdfFingerprint:'c'.repeat(64)});
 assert.notEqual(changed.findings.U002?.passages?.[0],'fine');
});
