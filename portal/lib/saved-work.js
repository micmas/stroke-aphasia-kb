import {progressMarker} from '../web/work-progress.js';
// Private, unfinished review copies. These are never approval records or GitHub submissions.
const hash=async text=>[...new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(text)))].map(b=>b.toString(16).padStart(2,'0')).join('');
export async function savedWork(request,bucket,reviewer){
 const headers={'Cache-Control':'private, no-store'};
 const reply=(body,status=200)=>Response.json(body,{status,headers});
 if(!reviewer?.email)return reply({error:'Sign in required'},401);
 const prefix=`review-work/${await hash(reviewer.email.toLowerCase())}/`;
 try{
  if(request.method==='GET'){
   const work=Object.create(null);let cursor;
   do{const page=await bucket.list({prefix,cursor});
    for(let i=0;i<page.objects.length;i+=20){const rows=await Promise.all(page.objects.slice(i,i+20).map(async o=>{const obj=await bucket.get(o.key);return obj?obj.json():null;}));for(const r of rows)if(r)work[r.id]=r;}
    cursor=page.truncated?page.cursor:undefined;
   }while(cursor);
   return reply({work});
  }
  if(request.method!=='POST')return reply({error:'Method not allowed'},405);
  if(request.headers.get('Origin')!==new URL(request.url).origin)return reply({error:'Save from the review site'},403);
  const raw=await request.text();if(raw.length>1000000)return reply({error:'Review is too large to save'},413);
  let body;try{body=JSON.parse(raw);}catch{return reply({error:'Invalid review'},400);}
  const {id,review,revision=null,submitted=false}=body;
  if(typeof id!=='string'||!id||id.length>500||!review||typeof review!=='object'||Array.isArray(review)||!/^(?:sha256:)?[a-f0-9]{64}$/.test(review.digest||'')||typeof submitted!=='boolean')return reply({error:'Invalid review'},400);
  const key=prefix+await hash(id)+'.json',old=await bucket.get(key),current=old?await old.json():null;
  if((current?.revision||null)!==revision)return reply({error:'A newer central copy exists. Load it before saving.',current},409);
  const record={id,review,revision:crypto.randomUUID(),saved_at:new Date().toISOString(),submitted};
  const result=await bucket.put(key,JSON.stringify(record),{onlyIf:old?{etagMatches:old.etag}:{etagDoesNotMatch:'*'},httpMetadata:{contentType:'application/json'}});
  if(!result)return reply({error:'Another save arrived first. Reload the central copy before saving.'},409);
  // The public endpoint reads only this marker, never the saved review text.
  const marker=progressMarker(id,review);
  await bucket.put(`coverage/work/central-${await hash(reviewer.email.toLowerCase()+'\n'+id)}.json`,JSON.stringify({kind:'work',id,reviewer:reviewer.email,draft_digest:marker.digest,active:!submitted&&marker.active,submitted:record.saved_at}));
  return reply(record);
 }catch{return reply({error:'Central save unavailable. Your browser copy is retained.'},503);}
}
