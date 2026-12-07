import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {searchPage} from '../../explorer/chapter-presentation.js';
import {dysphagiaSearchData,renderDysphagiaSearch} from '../../staging/stroke/web/dysphagia-search.js';
const manifest=JSON.parse(readFileSync(new URL('../../screening/dysphagia/import-manifest.json',import.meta.url)));
class Node {
 constructor(tag){this.tag=tag;this.children=[];this.attrs={};this.textContent='';this.listeners={};}
 setAttribute(k,v){this.attrs[k]=v;}
 addEventListener(k,v){this.listeners[k]=v;}
 append(...nodes){this.children.push(...nodes);}
}
const all=n=>[n,...(n.children||[]).filter(x=>typeof x==='object').flatMap(all)];
const text=n=>[n.textContent,...(n.children||[]).map(c=>typeof c==='object'?text(c):c)].join(' ');
function dom(t){const d=globalThis.document,l=globalThis.location;globalThis.document={createElement:tag=>new Node(tag)};globalThis.location={hash:'#/search/'};t.after(()=>{globalThis.document=d;globalThis.location=l;});}
test('Dysphagia import counts keep batch provenance and do not fabricate executed queries or hits',()=>{
 const runs=dysphagiaSearchData(manifest);
 assert.equal(runs.length,8);assert.equal(runs.reduce((n,r)=>n+r.retrieved,0),33621);
 assert.equal(runs.find(r=>r.database==='embase').retrieved,8683);
 assert.equal(runs.find(r=>r.database==='wos').files.length,7);
 for(const run of runs){assert.equal(run.query,undefined);assert.equal(run.hits,undefined);assert.match(run.note,/not been verified/);assert.ok(run.prepared_query);}
 assert.equal(dysphagiaSearchData({...manifest,files:[]})[0].retrieved,null);
});
test('both chapters use the same headings and record structure, with distinct provenance',t=>{
 dom(t);
 const aphasia=searchPage({searches:[{id:'Q1',strategy:'q1',database:'pubmed',query:'original exact string',retrieved:3}],questions:{q1:['Test question','Test explanation']},databaseNames:{pubmed:'PubMed'}});
 const dysphagia=renderDysphagiaSearch(manifest);
 for(const page of [aphasia,dysphagia]){
  assert.equal(page.attrs.class,'editorial-page search-guide');
  assert.equal(all(page).find(n=>n.tag==='h1').textContent,'The questions behind our searches');
  assert.ok(all(page).some(n=>n.attrs.class?.split(' ').includes('search-counts')));
  assert.ok(all(page).some(n=>n.attrs.class==='search-question'));
  assert.equal(typeof all(page).find(n=>n.tag==='button').listeners.click,'function');
 }
 assert.match(text(aphasia),/original exact string/);
 const scroll=all(dysphagia).find(n=>n.attrs.class==='table-wrap search-table-scroll');
 assert.equal(scroll.attrs.tabindex,'0');assert.equal(scroll.attrs.role,'region');
 assert.ok(all(scroll).some(n=>n.attrs.class==='search-counts search-counts-wide'));
 assert.match(text(dysphagia),/Prepared search terms and import records/);
 assert.match(text(dysphagia),/file contains 8683/);
 assert.doesNotMatch(text(dysphagia),/50,893|q1_lesion|original exact string/);
 assert.ok(all(dysphagia).some(n=>n.attrs.href==='#/search/?q=q1_broad'));
});
test('question links filter the shared view without losing source warnings',t=>{
 dom(t);globalThis.location.hash='#/search/?q=q1_broad';
 const page=renderDysphagiaSearch(manifest);
 assert.equal(all(page).filter(n=>n.attrs.class==='search-question').length,2);
 assert.ok(all(page).some(n=>n.attrs.href==='#/search/'));
 globalThis.location.hash='#/search/?q=unknown';
 assert.match(text(renderDysphagiaSearch(manifest)),/No recorded search matches/);
});
