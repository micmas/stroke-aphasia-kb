import test from 'node:test';
import assert from 'node:assert/strict';
import worker from '../../deployment/public-site/worker.js';
test('Dysphagia root serves its chapter shell while Stroke KB keeps its landing page',async()=>{
 const fetch=async request=>new Response(new URL(request.url).pathname+new URL(request.url).search);
 const env={ASSETS:{fetch}};
 assert.equal(await (await worker.fetch(new Request('https://dysphagia-kb.app/?kb=approved'),env)).text(),'/dysphagia-home?kb=approved');
 assert.equal(await (await worker.fetch(new Request('https://stroke-kb.app/'),env)).text(),'/');
 assert.equal(await (await worker.fetch(new Request('https://dysphagia-kb.app/aphasia/'),env)).text(),'/aphasia/');
});
