// A progress marker is not an assessment: no review text, decision or approval is stored.
export async function workProgress(request,bucket,reviewer){
 const headers={'Cache-Control':'private, no-store'};
 if(request.method!=='POST')return new Response('Method not allowed',{status:405,headers});
 if(!reviewer?.email)return new Response('Sign in required',{status:401,headers});
 if(request.headers.get('Origin')!==new URL(request.url).origin)return new Response('Save from the review site',{status:403,headers});
 try{
  const raw=await request.text();if(raw.length>50000)return new Response('Too large',{status:413,headers});
  const body=JSON.parse(raw);
  if(!/^[a-f0-9-]{36}$/.test(body.client||'')||!Array.isArray(body.work)||body.work.length>50||body.work.some(r=>typeof r.id!=='string'||r.id.length>500||!/^(?:sha256:)?[a-f0-9]{64}$/.test(r.digest||'')||typeof r.active!=='boolean'))return new Response('Invalid progress markers',{status:400,headers});
  for(const r of body.work){
   const bytes=new TextEncoder().encode([reviewer.email,body.client,r.id].join('\n'));
   const key=[...new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))].map(b=>b.toString(16).padStart(2,'0')).join('');
   await bucket.put(`coverage/work/${key}.json`,JSON.stringify({kind:'work',id:r.id,reviewer:reviewer.email,client:body.client,draft_digest:r.digest,active:r.active,submitted:new Date().toISOString()}));
  }
  return Response.json({ok:true},{headers});
 }catch{return Response.json({error:'Progress could not sync. Your browser copy is retained.'},{status:503,headers});}
}
export async function readWorkProgress(bucket){
 let cursor;const rows=[];
 do{const page=await bucket.list({prefix:'coverage/work/',cursor});
  for(let i=0;i<page.objects.length;i+=20)rows.push(...await Promise.all(page.objects.slice(i,i+20).map(async o=>(await bucket.get(o.key)).json())));
  cursor=page.truncated?page.cursor:undefined;
 }while(cursor);
 return rows.filter(r=>r.active);
}
