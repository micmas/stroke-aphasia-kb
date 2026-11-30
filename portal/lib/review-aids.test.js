import test from 'node:test';import assert from 'node:assert/strict';import {gzipSync} from 'node:zlib';import {reviewAids} from './review-aids.js';
test('lossless review delivery and traversal protection',async()=>{
 const text='<html>Source quotation: α → β</html>',reads=[];
 const bucket={get:async key=>{reads.push(key);return{body:new Response(gzipSync(text)).body};}};
 const r=await reviewAids(new Request('https://test/review-aids/batch/DYS_0123456789abcdef/review.html'),bucket);
 assert.equal(await r.text(),text);assert.ok(r.headers.get('Content-Security-Policy').includes("default-src 'none'"));
 const bad=await reviewAids(new Request('https://test/review-aids/secret.json'),bucket);assert.equal(bad.status,404);assert.equal(reads.length,1);
});
test('original PDFs retain their bytes and can use the browser PDF viewer',async()=>{
 const pdf='%PDF-1.7 original bytes';
 const r=await reviewAids(new Request('https://test/review-aids/batch/DYS_0123456789abcdef/assets/'+'a'.repeat(64)+'.pdf'),{get:async()=>({body:new Response(pdf).body})});
 assert.equal(await r.text(),pdf);assert.equal(r.headers.get('Content-Type'),'application/pdf');assert.equal(r.headers.get('Content-Security-Policy'),null);
});
