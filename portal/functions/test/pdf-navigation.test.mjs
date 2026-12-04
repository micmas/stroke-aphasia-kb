import test from 'node:test';
import assert from 'node:assert/strict';
import {pdfScrollTarget} from '../../web/pdf-navigation.js';

test('sideways tables navigate to the page, not the misplaced horizontal word box',()=>{
  const right={scrollTop:4608,getBoundingClientRect:()=>({top:25})};
  const page={getBoundingClientRect:()=>({top:-882})};
  const word={dataset:{rotated:'true'},getBoundingClientRect:()=>({top:1000})};
  assert.equal(pdfScrollTarget(right,page,word),3641);
  assert.equal(pdfScrollTarget(right,page),3641);
});
test('upright quotations use viewport coordinates regardless of offset parent',()=>{
  const right={scrollTop:300,getBoundingClientRect:()=>({top:100})};
  const page={getBoundingClientRect:()=>({top:20})};
  const word={dataset:{rotated:'false'},getBoundingClientRect:()=>({top:400})};
  assert.equal(pdfScrollTarget(right,page,word),440);
});
