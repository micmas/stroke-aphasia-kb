import {test} from 'node:test';
import assert from 'node:assert/strict';
import {sendMonthly,monthlyMessage} from './monthly.js';
const report={runs:[{run_id:'42',month:'2027-01',date:'2026-12-31T23:30:00Z',failed_searches:0,scope:'PubMed only',chapters:{aphasia:{added:2},dysphagia:{added:1},practice:{added:0}}}]};
test('monthly counts, delivery retries, and no false success on email failure',async()=>{
 const objects=new Map(),env={MONTHLY_TO:'uq@example.test',REPORTS:{head:async k=>objects.get(k),put:async(k,v)=>objects.set(k,v)}};
 const fetcher=async()=>Response.json(report),now=new Date('2027-01-01T02:30:00Z');
 assert.match(monthlyMessage(report).body,/3 new papers/);
 await assert.rejects(sendMonthly(env,async()=>{throw Error('unverified destination');},fetcher,now));
 assert.equal(objects.size,0);
 let sent=0;await sendMonthly(env,async()=>sent++,fetcher,now);await sendMonthly(env,async()=>sent++,fetcher,now);
 assert.equal(sent,1);
});
