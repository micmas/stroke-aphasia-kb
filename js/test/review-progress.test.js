import test from 'node:test';import assert from 'node:assert/strict';
import {progressChart,APPROVAL_STAGES} from '../../explorer/review-progress.js';
class Node{constructor(tag){this.tag=tag;this.children=[];this.attrs={};this.textContent='';}setAttribute(k,v){this.attrs[k]=v;}append(...n){this.children.push(...n);}}
const all=n=>[n,...n.children.flatMap(all)];
test('published approvals have separate finding units and preserve Automatic provenance',t=>{
 const original=globalThis.document;globalThis.document={createElement:tag=>new Node(tag)};t.after(()=>{globalThis.document=original;});
 const chart=progressChart({human:2,automatic:5,unreported:0},APPROVAL_STAGES,'Published approved findings');
 assert.match(chart.attrs['aria-label'],/Published approved findings.*Automatic: 5/);
 assert.deepEqual(all(chart).filter(n=>n.tag==='strong').map(n=>n.textContent),['2','5','0']);
 const unknown=progressChart({human:null,automatic:null},APPROVAL_STAGES);
 assert.deepEqual(all(unknown).filter(n=>n.tag==='strong').map(n=>n.textContent),['—','—','—']);
});
