import test from 'node:test';
import assert from 'node:assert/strict';
import {loadChapterDrafts} from '../../web/chapter-drafts.js';

test('annotation metadata selects the marked PDF without changing findings or review versions', async () => {
  const packet = {schema:'shared-review-v1',chapter:'dysphagia',
    paper:{citation:'@DYS_example',title:'Example',pdf:'/marked.pdf',annotated_pdf:'/marked.pdf',original_pdf:'/original.pdf',sha256:'source-hash',annotation_passages_missed:2},
    findings:[{id:'U001',source_path:'dysphagia/example/U001',claim:'Original finding'}],
    bindings:{'dysphagia/example/U001':{digest:'existing-review-version'}}};
  const before=structuredClone(packet);
  const result=await loadChapterDrafts({papers:[{packet:'/packet.json'}]},async()=>packet);
  assert.deepEqual(result.kb.findings,before.findings);
  assert.deepEqual(result.bindings,before.bindings);
  assert.deepEqual(result.papers['@DYS_example'],{annotated:'/marked.pdf',source:'/original.pdf',sha256:'source-hash',original:false,annotation_passages_missed:2});
  assert.deepEqual(packet,before);
});

test('legacy packets retain their original PDF and are not labelled annotated', async () => {
  const result=await loadChapterDrafts({papers:[{packet:'/packet.json'}]},async()=>({
    schema:'shared-review-v1',chapter:'dysphagia',paper:{citation:'@old',title:'Older packet',pdf:'/original.pdf',sha256:'source-hash'},findings:[],bindings:{}}));
  assert.equal(result.papers['@old'].annotated,'/original.pdf');
  assert.equal(result.papers['@old'].source,'/original.pdf');
  assert.equal(result.papers['@old'].original,true);
});

test('multiple findings in one draft retain every clinical approval requirement',async()=>{
  const findings=['U001','U002'].map(id=>({id,source_path:'shared',source_kind:'proposal',target:'swallowing safety',source_id:'treatment',claim:''}));
  const packet={schema:'shared-review-v1',chapter:'dysphagia',paper:{citation:'@test',title:'Test',pdf:'/source.pdf'},findings,bindings:{shared:{digest:'unchanged'}}};
  const result=await loadChapterDrafts({papers:[{packet:'/packet.json'}]},async()=>packet);
  assert.deepEqual(Object.keys(result.bindings.shared.clinical_claim_requirements),['U001','U002']);
  assert.equal(result.bindings.shared.digest,'unchanged');
  assert.deepEqual(packet.bindings.shared,{digest:'unchanged'});
});
