import test from 'node:test';
import assert from 'node:assert/strict';
import {chapterReviewLabel} from '../../web/chapter-review-status.js';
const path='dysphagia/paper/F123';
const saved={digest:'d',updated_at:'2026-12-04T05:00:00Z',review:{verdict:'agree_defer'}};
test('successful POST receipt displays without reloading',()=>{
 assert.equal(chapterReviewLabel(path,{...saved,submission:{receipt:{file:'inbox/x'}}},{}),'Submitted to GitHub · not approved');
});
test('earlier submitted review cannot mask a later unsent assessment',()=>{
 const state={chapterSubmissions:[{path,digest:'d',created_at:'2026-12-04T04:00:00Z',receipt:'receipt'}],chapterOutcomes:[{path,digest:'d',submitted:'2026-12-04T04:00:00Z',applied_at:'2026-12-04T06:00:00Z',status:'recorded'}]};
 assert.equal(chapterReviewLabel(path,saved,state),'Saved assessment · not submitted to GitHub');
});
test('pending delivery remains distinct from applied publication',()=>{
 assert.equal(chapterReviewLabel(path,{...saved,submission:{last_error:'retry'}},{}),'Saved securely · GitHub delivery pending');
 assert.equal(chapterReviewLabel(path,saved,{chapterOutcomes:[{path,digest:'d',submitted:saved.updated_at,published:true}]}),'Published in the KB');
});

test('an approval assessment without an outbox receipt is not called submitted',()=>{
 assert.equal(chapterReviewLabel(path,{...saved,review:{verdict:'approve'}},{}),'Saved approval assessment · not submitted to GitHub');
});
