import {test} from 'node:test';
import assert from 'node:assert/strict';
import {handleEmail,classify,assess,mailbox,authentication,authResults,rawHeaders,MAX_BYTES} from './inbound.js';

const RCPT='alerts-test-only@example.test';   // stands in for the secret address; the real one is never in Git
// What Cloudflare Email Routing writes on top of a message it accepted.
const auth=(dmarc,from,rest='')=>`mx.cloudflare.net; dmarc=${dmarc} header.from=${from} policy.dmarc=none${rest}`;
const PASS=auth('pass','clarivate.com','; dkim=pass header.d=clarivate.com header.s=s1; spf=pass (mx.cloudflare.net: domain of bounce@mail.clarivate.com designates 192.0.2.1 as permitted sender) smtp.mailfrom=bounce@mail.clarivate.com');
const UQ=auth('pass','uq.edu.au','; dkim=pass header.d=uq.edu.au; spf=pass smtp.mailfrom=m.massontrottier@uq.edu.au');

// The bucket: put honours onlyIf {etagDoesNotMatch:'*'} (create only), as R2 does, returning null when the object exists.
function setup(extra={}){
 const objects=new Map();
 const REPORTS={
  put:async(k,v,options={})=>{
   if(options.onlyIf?.etagDoesNotMatch==='*'&&objects.has(k))return null;   // check and write are one step, as in R2
   objects.set(k,v);return {key:k};
  },
  delete:async k=>{objects.delete(k);},
 };
 return {objects,env:{ALERT_RCPT:RCPT,MONTHLY_TO:'uq@example.test',REPORTS,...extra}};
}
// A message as Email Routing hands it over. `top` is the header block exactly as received:
// the receiving server's Authentication-Results comes first, the sender's own headers after it.
function mail({from='noreply@clarivate.com',to=RCPT,header='Web of Science Alerts <noreply@clarivate.com>',body='Greetings! You have a saved search alert.',
  results=PASS,top=results===null?[]:[`Authentication-Results: ${results}`],headers=[],size}={}){
 const lines=[...top,...(header===null?[]:[`From: ${header}`]),'Subject: Alert','Message-ID: <m1@clarivate.com>',...headers];
 const raw=new TextEncoder().encode(`${lines.join('\r\n')}\r\n\r\n${body}`);
 const calls={rejected:null,forwarded:[]};
 return {calls,raw,message:{from,to,rawSize:size??raw.byteLength,raw:new Response(raw).body,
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

test('authenticated vendor alert: claim, raw message and envelope stored; copy forwarded once; redelivery is a no-op',async()=>{
 const {objects,env}=setup(),m=mail(),now=new Date('2026-12-10T05:00:00Z');
 const result=await handleEmail(m.message,env,null,now);
 assert.equal(result.trust,'vendor');assert.match(result.id,/^[0-9a-f]{32}$/);
 // The claim is written first, so a second delivery stops before it stores or forwards anything.
 assert.deepEqual([...objects.keys()],[`monthly-alerts/seen/${result.id}.json`,`monthly-alerts/inbox/${result.id}.eml`,`monthly-alerts/inbox/${result.id}.json`]);
 const envelope=JSON.parse(objects.get(`monthly-alerts/inbox/${result.id}.json`));
 assert.deepEqual(Object.keys(envelope),['id','raw_sha256','message_id','envelope_from','header_from','subject','received_at','trust','auth','size','auth_results']);
 assert.equal(envelope.raw_sha256.slice(0,32),result.id);assert.equal(envelope.message_id,'<m1@clarivate.com>');
 assert.equal(envelope.received_at,'2026-12-10T05:00:00.000Z');assert.equal(envelope.auth,'pass');assert.equal(envelope.auth_results,PASS);
 assert.equal(envelope.header_from,'Web of Science Alerts <noreply@clarivate.com>');
 assert.ok(!JSON.stringify(envelope).includes(RCPT));
 assert.deepEqual(m.calls.forwarded,[['uq@example.test',result.id]]);
 const again=mail();assert.deepEqual(await handleEmail(again.message,env),{stored:false,reason:'duplicate',id:result.id});
 assert.equal(objects.size,3);assert.deepEqual(again.calls.forwarded,[]);
});

test('two concurrent deliveries of one message: exactly one stores and forwards',async()=>{
 const {objects,env}=setup(),a=mail(),b=mail();
 const results=await Promise.all([handleEmail(a.message,env),handleEmail(b.message,env)]);
 assert.deepEqual(results.map(r=>r.stored).sort(),[false,true]);
 assert.equal(results.find(r=>!r.stored).reason,'duplicate');
 assert.equal(a.calls.forwarded.length+b.calls.forwarded.length,1);   // never forwarded twice
 assert.equal(objects.size,3);
});

test('a failed store gives the claim back, so the retry is accepted',async()=>{
 const {objects,env}=setup(),put=env.REPORTS.put;
 env.REPORTS.put=async(k,v,o)=>{if(k.endsWith('.eml'))throw Error('R2 unavailable');return put(k,v,o);};
 const first=mail();await assert.rejects(handleEmail(first.message,env),/R2 unavailable/);
 assert.equal(objects.size,0);assert.deepEqual(first.calls.forwarded,[]);
 env.REPORTS.put=put;
 const retry=mail();assert.equal((await handleEmail(retry.message,env)).stored,true);
});

test('Authentication-Results present: an aligned pass is required before a vendor is trusted or copied',async()=>{
 const cases=[
  ['dmarc pass',PASS,'vendor','pass'],
  ['aligned dkim pass alone','mx.cloudflare.net; dkim=pass header.d=clarivate.com; spf=softfail smtp.mailfrom=relay.example.test','vendor','pass'],
  ['aligned spf pass alone','mx.cloudflare.net; spf=pass smtp.mailfrom=bounce@em.clarivate.com','vendor','pass'],
  ['dmarc fail','mx.cloudflare.net; dmarc=fail header.from=clarivate.com; dkim=pass header.d=evil.test; spf=pass smtp.mailfrom=evil.test','quarantine','fail'],
  ['dmarc permerror',auth('permerror','clarivate.com'),'quarantine','fail'],
  ['spf softfail, nothing passes','mx.cloudflare.net; spf=softfail smtp.mailfrom=clarivate.com; dkim=none','quarantine','fail'],
  ['dkim fail, nothing passes','mx.cloudflare.net; dkim=fail header.d=clarivate.com','quarantine','fail'],
  ['passes for someone else only','mx.cloudflare.net; dkim=pass header.d=evil.test; spf=pass smtp.mailfrom=bounce@evil.test','quarantine','none'],
  ['dmarc pass for another domain',auth('pass','evil.test'),'quarantine','none'],
  ['nothing checked','mx.cloudflare.net; dkim=none; spf=none smtp.mailfrom=clarivate.com; dmarc=none header.from=clarivate.com','quarantine','none'],
 ];
 for(const [name,results,trust,verdict] of cases){
  const {objects,env}=setup(),m=mail({results,body:name});
  const result=await handleEmail(m.message,env);
  assert.equal(result.trust,trust,name);
  assert.equal(m.calls.rejected,null,name);                                  // held for a person, never bounced
  assert.deepEqual(m.calls.forwarded,trust==='vendor'?[['uq@example.test',result.id]]:[],name);   // quarantined mail is never copied
  const folder=trust==='vendor'?'inbox':'quarantine';
  const envelope=JSON.parse(objects.get(`monthly-alerts/${folder}/${result.id}.json`));
  assert.equal(envelope.auth,verdict,name);
  assert.equal(envelope.quarantine_reason,trust==='vendor'?undefined:`auth-${verdict}`,name);
 }
});

test('Authentication-Results absent or spoofed: a vendor From proves nothing',async()=>{
 // Absent: the receiving server said nothing about the message.
 let {objects,env}=setup(),m=mail({results:null});
 let result=await handleEmail(m.message,env);
 assert.equal(result.trust,'quarantine');assert.deepEqual(m.calls.forwarded,[]);
 assert.equal(JSON.parse(objects.get(`monthly-alerts/quarantine/${result.id}.json`)).quarantine_reason,'auth-missing');
 // Spoofed: the sender wrote a passing header itself. It is not from a trusted server.
 ({objects,env}=setup());m=mail({results:'mail.attacker.test; dmarc=pass header.from=clarivate.com; dkim=pass header.d=clarivate.com'});
 result=await handleEmail(m.message,env);
 assert.equal(result.trust,'quarantine');assert.deepEqual(m.calls.forwarded,[]);
 assert.equal(JSON.parse(objects.get(`monthly-alerts/quarantine/${result.id}.json`)).quarantine_reason,'auth-untrusted');
 // Spoofed underneath: only the topmost header (the receiving server's) is read.
 ({objects,env}=setup());
 m=mail({top:[`Authentication-Results: ${auth('fail','clarivate.com')}`,`Authentication-Results: ${PASS}`]});
 result=await handleEmail(m.message,env);
 assert.equal(result.trust,'quarantine');assert.deepEqual(m.calls.forwarded,[]);
 assert.equal(JSON.parse(objects.get(`monthly-alerts/quarantine/${result.id}.json`)).auth_results,auth('fail','clarivate.com'));
 // A header the sender put first is not the receiving server's unless that server is trusted.
 assert.equal(authentication('mx.cloudflare.net.attacker.test; dmarc=pass header.from=clarivate.com','clarivate.com'),'untrusted');
 assert.equal(authentication('other-mx.example.test; dmarc=pass header.from=clarivate.com','clarivate.com',{AUTH_SERVERS:'other-mx.example.test'}),'pass');
 assert.equal(authentication('','clarivate.com'),'missing');
});

test('From must be one mailbox: several addresses or a malformed header are quarantined',async()=>{
 assert.equal(mailbox('Web of Science Alerts <noreply@clarivate.com>'),'noreply@clarivate.com');
 assert.equal(mailbox('NoReply@Clarivate.com'),'noreply@clarivate.com');
 assert.equal(mailbox('"Alerts, Scopus" <alerts@email.scopus.com>'),'alerts@email.scopus.com');
 assert.equal(mailbox('noreply@clarivate.com (Web of Science)'),'noreply@clarivate.com');
 assert.equal(mailbox('"a@clarivate.com" <Evil@Bad.test>'),'evil@bad.test');       // the display name is not the sender
 for(const bad of ['noreply@clarivate.com, evil@bad.test','Alerts <noreply@clarivate.com>, Evil <evil@bad.test>','<noreply@clarivate.com> <evil@bad.test>',
   'noreply@clarivate.com <evil@bad.test>','Alerts <noreply@clarivate.com> evil@bad.test','alerts: noreply@clarivate.com;','Alerts <noreply@clarivate.com',
   '"Alerts <noreply@clarivate.com>','noreply@clarivate','@clarivate.com','','Alerts','noreply@clarivate.com\r\nBcc: x@y.test'])
  assert.equal(mailbox(bad),'',bad);
 // Stored, held and never copied: two addresses in one header, and two From headers.
 for(const options of [{header:'Alerts <noreply@clarivate.com>, Evil <evil@bad.test>'},{headers:['From: Second <second@clarivate.com>'],body:'two'},{header:null,body:'none'}]){
  const {objects,env}=setup(),m=mail(options);
  const result=await handleEmail(m.message,env);
  assert.equal(result.trust,'quarantine');assert.deepEqual(m.calls.forwarded,[]);assert.equal(m.calls.rejected,null);
  assert.equal(JSON.parse(objects.get(`monthly-alerts/quarantine/${result.id}.json`)).quarantine_reason,'from-header');
 }
});

test('no forwarding loops: mail that came through UQ, was already forwarded, or when copies are off',async()=>{
 for(const [options,extra] of [[{from:'m.massontrottier@uq.edu.au'},{}],[{from:'bounce@student.uq.edu.au',body:'b'},{}],
   [{headers:['X-StrokeKB-Alert: abc'],body:'c'},{}],[{body:'d'},{FORWARD_VENDOR_COPY:'false'}]]){
  const {env}=setup(extra),m=mail(options);
  assert.equal((await handleEmail(m.message,env)).trust,'vendor');
  assert.deepEqual(m.calls.forwarded,[]);
 }
 const {env}=setup(),m=mail({body:'e'});m.message.forward=async()=>{throw Error('destination not verified');};
 assert.equal((await handleEmail(m.message,env)).stored,true);   // a failed copy never loses or bounces the alert
});

test('manual forwards need the exact allow-listed sender, authenticated; everyone else is quarantined silently',async()=>{
 const {objects,env}=setup();
 const own=mail({from:'M.MassonTrottier@uq.edu.au',header:'Michele <m.massontrottier@uq.edu.au>',results:UQ});
 assert.equal((await handleEmail(own.message,env)).trust,'forward');assert.deepEqual(own.calls.forwarded,[]);
 const colleague=mail({from:'someone@uq.edu.au',header:'Someone <someone@uq.edu.au>',body:'other',results:UQ});
 const held=await handleEmail(colleague.message,env);
 assert.equal(held.trust,'quarantine');assert.equal(colleague.calls.rejected,null);assert.deepEqual(colleague.calls.forwarded,[]);
 assert.ok(objects.has(`monthly-alerts/quarantine/${held.id}.eml`)&&objects.has(`monthly-alerts/quarantine/${held.id}.json`));
 assert.equal(JSON.parse(objects.get(`monthly-alerts/quarantine/${held.id}.json`)).quarantine_reason,'sender');
 assert.equal(classify('someone@uq.edu.au','Someone <someone@uq.edu.au>',{FORWARD_ALLOWLIST:'a@x.test, Someone@UQ.edu.au'},UQ),'forward');
 // The allow-listed envelope sender alone is a claim: without authentication for that domain it is held.
 for(const [results,reason] of [[null,'auth-missing'],['mx.cloudflare.net; spf=fail smtp.mailfrom=m.massontrottier@uq.edu.au','auth-fail'],
   ['mx.cloudflare.net; spf=pass smtp.mailfrom=bounce@evil.test; dkim=pass header.d=evil.test','auth-none']])
  assert.deepEqual(assess('m.massontrottier@uq.edu.au',['Michele <m.massontrottier@uq.edu.au>'],results??'',{}).reason,reason);
 // A redirect from the allow-listed mailbox keeps the vendor as sender: SPF vouches for the forwarder.
 assert.equal(classify('m.massontrottier@uq.edu.au','Scopus <alerts@scopus.com>',{},'mx.cloudflare.net; spf=pass smtp.mailfrom=m.massontrottier@uq.edu.au; dkim=none'),'forward');
 // ...but not when the vendor's own domain says the message is not authentic.
 assert.equal(classify('m.massontrottier@uq.edu.au','Scopus <alerts@scopus.com>',{},'mx.cloudflare.net; spf=pass smtp.mailfrom=m.massontrottier@uq.edu.au; dmarc=fail header.from=scopus.com'),'quarantine');
});

test('vendor trust follows the visible sender domain, including subdomains but not look-alikes',()=>{
 const pass=domain=>auth('pass',domain);
 assert.equal(classify('x@y.test','Scopus <alerts@email.scopus.com>',{},pass('scopus.com')),'vendor');
 assert.equal(classify('x@y.test','"EBSCO" <ephost@epnet.com>',{},pass('epnet.com')),'vendor');
 assert.equal(classify('x@y.test','alerts@notclarivate.com',{},pass('notclarivate.com')),'quarantine');
 assert.equal(classify('x@y.test','Evil <a@clarivate.com.evil.test>',{},pass('clarivate.com.evil.test')),'quarantine');
 assert.equal(classify('x@y.test','"a@clarivate.com" <evil@bad.test>',{},pass('bad.test')),'quarantine');
 assert.equal(classify('x@y.test','Scopus <alerts@email.scopus.com>'),'quarantine');          // no Authentication-Results at all
 assert.equal(classify('x@y.test','Scopus <alerts@scopus.com>',{},'mx.cloudflare.net; dkim=pass header.d=com'),'quarantine');   // a bare TLD aligns with nothing
});

test('header parsing reads the received bytes: folded lines, order and the topmost value',()=>{
 const raw=new TextEncoder().encode('Authentication-Results: mx.cloudflare.net;\r\n\tdkim=pass header.d=clarivate.com;\r\n spf=pass (a comment; with a semicolon) smtp.mailfrom="bounce@clarivate.com"\r\nFrom: A <a@clarivate.com>\r\nauthentication-results: second\r\n\r\nFrom: not-a-header@body.test\r\n');
 const fields=rawHeaders(raw);
 assert.deepEqual(fields.map(([name])=>name),['authentication-results','from','authentication-results']);
 const parsed=authResults(fields[0][1]);
 assert.equal(parsed.server,'mx.cloudflare.net');
 assert.deepEqual(parsed.results,[{method:'dkim',result:'pass',props:{'header.d':'clarivate.com'}},{method:'spf',result:'pass',props:{'smtp.mailfrom':'bounce@clarivate.com'}}]);
});
