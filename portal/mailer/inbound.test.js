import {test} from 'node:test';
import assert from 'node:assert/strict';
import {handleEmail,classify,address,MAX_BYTES} from './inbound.js';

const RCPT='alerts-test-only@example.test';   // stands in for the secret address; the real one is never in Git
function setup(extra={}){
 const objects=new Map();
 const env={ALERT_RCPT:RCPT,MONTHLY_TO:'uq@example.test',REPORTS:{head:async k=>objects.has(k)?{key:k}:null,put:async(k,v)=>{objects.set(k,v);}},...extra};
 return {objects,env};
}
function mail({from='noreply@clarivate.com',to=RCPT,header='Web of Science Alerts <noreply@clarivate.com>',body='Greetings! You have a saved search alert.',headers={},size}={}){
 const raw=new TextEncoder().encode(`From: ${header}\r\nSubject: Alert\r\n\r\n${body}`);
 const calls={rejected:null,forwarded:[]};
 return {calls,message:{from,to,rawSize:size??raw.byteLength,raw:new Response(raw).body,
  headers:new Headers({from:header,subject:'Alert','message-id':'<m1@clarivate.com>','authentication-results':'mx; dkim=pass',...headers}),
  setReject:reason=>{calls.rejected=reason;},forward:async(rcpt,extra)=>{calls.forwarded.push([rcpt,extra.get('X-StrokeKB-Alert')]);}}};
}

test('recipient secret is required and matched without regard to case',async()=>{
 const {objects,env}=setup();
 let m=mail();await handleEmail(m.message,{...env,ALERT_RCPT:undefined});
 assert.equal(m.calls.rejected,'Address not configured');
 m=mail({to:'someone-else@example.test'});await handleEmail(m.message,env);
 assert.equal(m.calls.rejected,'Unknown recipient');
 assert.equal(objects.size,0);
 m=mail({to:RCPT.toUpperCase()});const result=await handleEmail(m.message,env);
 assert.equal(m.calls.rejected,null);assert.equal(result.stored,true);
});

test('oversized mail is rejected before anything is stored',async()=>{
 const {objects,env}=setup(),m=mail({size:MAX_BYTES+1});
 assert.equal((await handleEmail(m.message,env)).reason,'size');
 assert.equal(m.calls.rejected,'Message too large');assert.equal(objects.size,0);
});

test('vendor alert: raw message, envelope and marker stored; copy forwarded once; redelivery is a no-op',async()=>{
 const {objects,env}=setup(),m=mail(),now=new Date('2026-12-10T05:00:00Z');
 const result=await handleEmail(m.message,env,null,now);
 assert.equal(result.trust,'vendor');assert.match(result.id,/^[0-9a-f]{32}$/);
 assert.deepEqual([...objects.keys()],[`monthly-alerts/inbox/${result.id}.eml`,`monthly-alerts/inbox/${result.id}.json`,`monthly-alerts/seen/${result.id}.json`]);
 const envelope=JSON.parse(objects.get(`monthly-alerts/inbox/${result.id}.json`));
 assert.deepEqual(Object.keys(envelope),['id','raw_sha256','message_id','envelope_from','header_from','subject','received_at','trust','size','auth_results']);
 assert.equal(envelope.raw_sha256.slice(0,32),result.id);assert.equal(envelope.message_id,'<m1@clarivate.com>');
 assert.equal(envelope.received_at,'2026-12-10T05:00:00.000Z');assert.equal(envelope.auth_results,'mx; dkim=pass');
 assert.ok(!JSON.stringify(envelope).includes(RCPT));
 assert.deepEqual(m.calls.forwarded,[['uq@example.test',result.id]]);
 const again=mail();assert.equal((await handleEmail(again.message,env)).reason,'duplicate');
 assert.equal(objects.size,3);assert.deepEqual(again.calls.forwarded,[]);
});

test('no forwarding loops: mail that came through UQ, was already forwarded, or when copies are off',async()=>{
 for(const [options,extra] of [[{from:'m.massontrottier@uq.edu.au'},{}],[{from:'bounce@student.uq.edu.au',body:'b'},{}],
   [{headers:{'x-strokekb-alert':'abc'},body:'c'},{}],[{body:'d'},{FORWARD_VENDOR_COPY:'false'}]]){
  const {env}=setup(extra),m=mail(options);
  assert.equal((await handleEmail(m.message,env)).trust,'vendor');
  assert.deepEqual(m.calls.forwarded,[]);
 }
 const {env}=setup(),m=mail({body:'e'});m.message.forward=async()=>{throw Error('destination not verified');};
 assert.equal((await handleEmail(m.message,env)).stored,true);   // a failed copy never loses or bounces the alert
});

test('manual forwards need the exact allow-listed sender; everyone else is quarantined silently',async()=>{
 const {objects,env}=setup();
 const own=mail({from:'M.MassonTrottier@uq.edu.au',header:'Michele <m.massontrottier@uq.edu.au>'});
 assert.equal((await handleEmail(own.message,env)).trust,'forward');assert.deepEqual(own.calls.forwarded,[]);
 const colleague=mail({from:'someone@uq.edu.au',header:'Someone <someone@uq.edu.au>',body:'other'});
 const held=await handleEmail(colleague.message,env);
 assert.equal(held.trust,'quarantine');assert.equal(colleague.calls.rejected,null);assert.deepEqual(colleague.calls.forwarded,[]);
 assert.ok(objects.has(`monthly-alerts/quarantine/${held.id}.eml`)&&objects.has(`monthly-alerts/quarantine/${held.id}.json`));
 assert.equal(classify('someone@uq.edu.au','Someone <someone@uq.edu.au>',{FORWARD_ALLOWLIST:'a@x.test, Someone@UQ.edu.au'}),'forward');
});

test('vendor trust follows the visible sender domain, including subdomains but not look-alikes',()=>{
 assert.equal(classify('x@y.test','Scopus <alerts@email.scopus.com>'),'vendor');
 assert.equal(classify('x@y.test','"EBSCO" <ephost@epnet.com>'),'vendor');
 assert.equal(classify('x@y.test','alerts@notclarivate.com'),'quarantine');
 assert.equal(classify('x@y.test','Evil <a@clarivate.com.evil.test>'),'quarantine');
 assert.equal(classify('x@y.test','"a@clarivate.com" <evil@bad.test>'),'quarantine');
 assert.equal(address('"a@clarivate.com" <Evil@Bad.test>'),'evil@bad.test');
});
