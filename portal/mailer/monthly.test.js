import {test} from 'node:test';
import assert from 'node:assert/strict';
import {sendMonthly,monthlyMessage,expiryNote} from './monthly.js';
const run=(id,date,extra={})=>({run_id:id,month:'2027-01',date,failed_searches:0,added:0,scope:'Scope note',chapters:{aphasia:{added:0},dysphagia:{added:0},practice:{added:0}},...extra});
const first=run('42','2026-12-31T23:30:00Z',{added:3,chapters:{aphasia:{added:2,pdf:{attempted:2,available:1,not_found:1,retry:0,excluded:0}},dysphagia:{added:1},practice:{added:0}}});
const store=()=>{const objects=new Map();return {objects,env:{MONTHLY_TO:'uq@example.test',REPORTS:{get:async k=>objects.has(k)?{json:async()=>JSON.parse(objects.get(k))}:null,put:async(k,v)=>objects.set(k,v)}}};};
const serve=report=>async()=>Response.json(report);

test('monthly counts, delivery retries, and no false success on email failure',async()=>{
 const {objects,env}=store(),report={runs:[first]},now=new Date('2027-01-01T02:30:00Z');
 const message=monthlyMessage(report,{now});
 assert.match(message.body,/3 new papers/);
 assert.match(message.body,/aphasia: 2 new papers\. Open-access PDFs: 1 saved of 2 checked\./);
 assert.match(message.body,/expire on 2027-12-10/);
 assert.equal(message.subject,'Stroke KB monthly search summary - 2027-01');
 await assert.rejects(sendMonthly(env,async()=>{throw Error('unverified destination');},serve(report),now));
 assert.equal(objects.size,0);
 let sent=0;await sendMonthly(env,async()=>sent++,serve(report),now);await sendMonthly(env,async()=>sent++,serve(report),now);
 assert.equal(sent,1);
 assert.deepEqual(JSON.parse(objects.get('monthly/email/2027-01.json')).covered_run_ids,['42']);
});

test('later runs: one update a day, only when they add papers, are partial, or fail',async()=>{
 const {objects,env}=store(),sent=[],send=async m=>sent.push(m);
 await sendMonthly(env,send,serve({runs:[first]}),new Date('2027-01-01T02:30:00Z'));
 // A quiet alerts run (nothing added, nothing wrong) sends nothing.
 const quiet=run('50','2027-01-05T20:20:00Z',{kind:'alerts',alerts:{processed:1,quarantined:0,failed:0,truncated:[]}});
 assert.deepEqual(await sendMonthly(env,send,serve({runs:[quiet,first]}),new Date('2027-01-06T02:30:00Z')),{sent:false,reason:'Already sent'});
 // A partial alert that adds papers triggers one update that names it.
 const partial=run('51','2027-01-06T20:20:00Z',{kind:'alerts',added:4,chapters:{aphasia:{added:0},dysphagia:{added:0},practice:{added:4}},alerts:{processed:1,quarantined:0,failed:0,truncated:['Stroke KB Practice q1']}});
 const day=new Date('2027-01-07T02:30:00Z');
 assert.equal((await sendMonthly(env,send,serve({runs:[partial,quiet,first]}),day)).kind,'update');
 assert.equal(sent.length,2);
 assert.match(sent[1].subject,/search update - 2027-01-07/);
 assert.match(sent[1].body,/4 new papers/);
 assert.match(sent[1].body,/full export is needed: Stroke KB Practice q1/);
 assert.doesNotMatch(sent[1].body,/3 new papers/);
 // The same day: a further failing run waits until tomorrow; then it is reported once.
 const failing=run('52','2027-01-07T01:00:00Z',{failed_searches:2});
 const all={runs:[failing,partial,quiet,first]};
 assert.equal((await sendMonthly(env,send,serve(all),new Date('2027-01-07T03:00:00Z'))).reason,'Daily update already sent');
 assert.equal((await sendMonthly(env,send,serve(all),new Date('2027-01-08T02:30:00Z'))).kind,'update');
 assert.match(sent[2].body,/2 searches failed/);
 assert.equal((await sendMonthly(env,send,serve(all),new Date('2027-01-09T02:30:00Z'))).sent,false);
 assert.equal(sent.length,3);
 assert.deepEqual(JSON.parse(objects.get('monthly/email/2027-01.json')).covered_run_ids.sort(),['42','50','51','52']);
});

test('receipts written before run tracking cover the runs delivered before they were sent',async()=>{
 const {objects,env}=store();let sent=0;
 objects.set('monthly/email/2027-01.json',JSON.stringify({sent_at:'2027-01-01T02:30:00Z',to:'uq@example.test',month:'2027-01'}));
 assert.equal((await sendMonthly(env,async()=>sent++,serve({runs:[first]}),new Date('2027-01-02T02:30:00Z'))).sent,false);
 const later=run('60','2027-01-03T20:20:00Z',{added:1});
 assert.equal((await sendMonthly(env,async()=>sent++,serve({runs:[later,first]}),new Date('2027-01-04T02:30:00Z'))).kind,'update');
 assert.equal(sent,1);
});

test('EBSCO expiry is a note, then a warning, then an expired warning',()=>{
 const history={alerts:[{status:'active',expires:'2027-12-10'},{status:'active',expires:null},{status:'draft',expires:'2026-01-01'}]};
 assert.match(expiryNote(history,new Date('2027-01-01T00:00:00Z')),/^EBSCOhost saved alerts and feeds expire on 2027-12-10/);
 assert.match(expiryNote(history,new Date('2027-11-20T00:00:00Z')),/^WARNING: .*expire on 2027-12-10 \(20 days\)/);
 assert.match(expiryNote(history,new Date('2027-12-20T00:00:00Z')),/^WARNING: .*expired on 2027-12-10/);
 assert.match(expiryNote({},new Date('2027-01-01T00:00:00Z')),/2027-12-10/);
});
