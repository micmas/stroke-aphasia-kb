import test from 'node:test';
import assert from 'node:assert/strict';
import { buildIndex } from '../../explorer/kb-index.js';
const f = {id:'f3',source_id:'brocas_area',source_path:'regions/brocas_area.md',source_kind:'region',target:'linguistic',target_kind:'impairment',claim:'Null result retained',direction:'no_effect'};
const kb = {entries:{brocas_area:{id:'brocas_area',bucket:'regions'}},findings:[f],canonicalPermalinks:{entries:{old:'brocas_area'},findings:{'regions/old.md/f1':'regions/brocas_area.md/f3','old/f1':'regions/brocas_area.md/f3'}}};
test('migration links resolve without double counting or rewriting the saved finding',()=>{
 const index=buildIndex(kb);
 assert.equal(index.byKey.get('regions/old.md/f1'),index.findings[0]);
 assert.equal(index.byKey.get('old/f1'),index.findings[0]);
 assert.equal(index.resolveEntry('old'),'brocas_area');
 assert.equal(index.findings.length,1);assert.equal(kb.findings[0].id,'f3');
});
test('live and ambiguous legacy keys are never replaced by aliases',()=>{
 const live={...f,id:'f1',source_id:'old',source_path:'regions/old.md'};
 const index=buildIndex({...kb,findings:[f,live,{...live,source_path:'drafts/old.md'}]});
 assert.equal(index.byKey.get('regions/old.md/f1').source_id,'old');
 assert.equal(index.byKey.has('old/f1'),false);
 assert.equal(index.resolveEntry('old'),'old');
});
test('missing destinations and unflattened cycles do not create broken aliases',()=>{
 const index=buildIndex({...kb,canonicalPermalinks:{entries:{old:'missing'},findings:{'old/f1':'missing/f1'}}});
 assert.equal(index.byKey.has('old/f1'),false);assert.equal(index.resolveEntry('old'),'old');
});
