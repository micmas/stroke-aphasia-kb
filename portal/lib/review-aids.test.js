import test from 'node:test';import assert from 'node:assert/strict';import {gzipSync} from 'node:zlib';import {reviewAids} from './review-aids.js';
test('lossless review delivery and traversal protection',async()=>{
 const text='<html>Source quotation: α → β</html>',reads=[];
 const bucket={get:async key=>{reads.push(key);return{body:new Response(gzipSync(text)).body};}};
 const r=await reviewAids(new Request('https://test/review-aids/batch/DYS_0123456789abcdef/review.html'),bucket);
 assert.equal(await r.text(),text);assert.ok(r.headers.get('Content-Security-Policy').includes("default-src 'none'"));
 const bad=await reviewAids(new Request('https://test/review-aids/secret.json'),bucket);assert.equal(bad.status,404);assert.equal(reads.length,1);
});
