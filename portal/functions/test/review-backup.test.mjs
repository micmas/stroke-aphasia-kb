import {test} from 'node:test';
import assert from 'node:assert/strict';
import {browserReviewBackup} from '../../web/review-backup.js';
const storage = rows => ({length:Object.keys(rows).length,key:i=>Object.keys(rows)[i],getItem:k=>rows[k]});
test('backup preserves old draft work and excludes secrets and other chapters',()=>{
 const result=browserReviewBackup(storage({'review:retired':'{"previous":{"digest":"old"}}','review-backup:paper:1':'{"verdict":"agree_defer"}','auth-token':'"secret"','dysphagia:user:review:other':'{}'}));
 assert.deepEqual(Object.keys(result.records),['review:retired','review-backup:paper:1']);
 assert.equal(result.records['review:retired'].previous.digest,'old');
 assert.equal(result.purpose,'recovery-only');
});
test('chapter-scoped backup reports corrupt records without dropping valid ones',()=>{
 const result=browserReviewBackup(storage({'dysphagia:user:review:one':'{}','dysphagia:user:review:bad':'broken','review:aphasia':'{}','dysphagia:other:review:one':'{}'}),'dysphagia:user:');
 assert.deepEqual(result.records,{'review:one':{}});assert.deepEqual(result.errors,['review:bad']);
});
test('shared passage checks belong only to the signed-in reviewer',()=>{
 const result=browserReviewBackup(storage({'sample-checks:v1:me@example.org':'{"checks":{"one":true}}','sample-checks:v1:other@example.org':'{}'}),'','ME@example.org');
 assert.deepEqual(Object.keys(result.records),['sample-checks:v1:me@example.org']);
});
