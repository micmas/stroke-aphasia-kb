import {monthlyRecords,monthlyManifest} from '../../portal/lib/monthly-records.js';
import {flushSubmissions} from '../../portal/lib/chapter-submissions.js';
import {savedWork} from '../../portal/lib/saved-work.js';
import {workProgress} from '../../portal/lib/work-progress.js';
import {draftReviews} from '../../portal/lib/draft-reviews.js';
import {reviewAids} from '../../portal/lib/review-aids.js';
import {uploads} from './uploads.js';
import {verifyAccessJwt} from '../../staging/dysphagia/functions/_middleware.js';
import {onRequest as decisions,liveExclusions} from '../../staging/dysphagia/functions/api/decisions.js';
import {serveOpenAccess,syncOaDecisions,invalidateDecisionReadiness} from '../../portal/lib/open-access.js';
export default {
 async scheduled(controller,env){
  try{await flushSubmissions(env);}catch{console.warn('Review delivery is pending; retry on the next scheduled run.');}
  try{
   let caughtUp=true;
   for(const stage of ['title_abstract','full_text']){
    const cursorKey=stage==='title_abstract'?'open-access/decision-cursor.json':'open-access/fulltext-cursor.json';
    const progress=await env.PRIVATE.get(cursorKey);
    const cursor=progress?await progress.json():{};
    // Follow append-only changes, reading each record's current value. A correction
    // is handled next even if the reviewer has already screened thousands of papers.
    const rows=await env.SCREENING.prepare(`SELECT e.rowid AS event_id,CAST(j.key AS INTEGER) AS item_index,e.reviewer,d.value
     FROM ${stage==='title_abstract'?'decision_events':'fulltext_events'} e,json_each(e.changes) j
     JOIN ${stage==='title_abstract'?'screening_decisions':'fulltext_decisions'} d ON d.reviewer=e.reviewer AND d.record_id=json_extract(j.value,'$.id')
     WHERE e.rowid > ? OR (e.rowid = ? AND CAST(j.key AS INTEGER) > ?)
     ORDER BY e.rowid,CAST(j.key AS INTEGER) LIMIT 100`).bind(cursor.event||0,cursor.event||0,cursor.item??-1).all();
    const groups=new Map();
    for(const row of rows.results){const value=JSON.parse(row.value);if(!groups.has(row.reviewer))groups.set(row.reviewer,new Map());groups.get(row.reviewer).set(value.id,value);}
    for(const [reviewer,items]of groups)await syncOaDecisions(env.PRIVATE,reviewer,[...items.values()]);
    const last=rows.results.at(-1);
    if(last)await env.PRIVATE.put(cursorKey,JSON.stringify({event:last.event_id,item:last.item_index}));
    if(rows.results.length===100){
     caughtUp=false;
     await env.PRIVATE.delete('open-access/decisions-ready.json');
    }
   }
   if(caughtUp)await env.PRIVATE.put('open-access/decisions-ready.json',JSON.stringify({version:2,at:new Date().toISOString()}));
  }catch(error){
   await invalidateDecisionReadiness(env.PRIVATE);
   throw error;
  }
 },
 async fetch(request,env){
  const url=new URL(request.url);
  if(!env.ACCESS_AUD)return new Response('Dysphagia review sign-in is being configured.',{status:503});
  let reviewer;
  try{
   const token=request.headers.get('Cf-Access-Jwt-Assertion');
   if(!token)throw new Error('No sign-in');
   const identity=await verifyAccessJwt(token,env);
   reviewer={email:String(identity.email).toLowerCase(),name:identity.name||null};
  }catch{return new Response('Sign in through Cloudflare Access to open Dysphagia review.',{status:401});}
  if(url.pathname==='/api/saved-work')return savedWork(request,env.PRIVATE,reviewer);
  if(url.pathname==='/api/work-progress')return workProgress(request,env.PRIVATE,reviewer);
  if(url.pathname==='/api/draft-reviews')return draftReviews(request,env,reviewer);
  if(url.pathname==='/api/review-aids'){
   const res=await env.ASSETS.fetch(new Request(new URL('/chapter-library.json',request.url)));
   if(res.ok){const library=await res.json();return Response.json({library:'/chapter-library.json',updated_at:library.updated_at,papers:library.packets.map(p=>({id:p.paper.id,title:p.paper.title,packet:true}))},{headers:{'Cache-Control':'private, no-store'}});}
  }
  if(url.pathname==='/api/review-aids'||url.pathname.startsWith('/review-aids/'))return reviewAids(request,env.PRIVATE);
  if(url.pathname==='/api/me')return Response.json(reviewer);
  if(url.pathname==='/api/upload')return uploads(request,env,reviewer);
  if(url.pathname==='/api/full-text')return decisions({request,env,data:{reviewer}},'full_text');
  if(url.pathname==='/api/decisions')return decisions({request,env,data:{reviewer}});
  if(url.pathname==='/api/open-access'){
   if(url.searchParams.get('available')==='1'){
    const response=await serveOpenAccess(request,env.PRIVATE);
    if(!response.ok)return response;
    const data=await response.json();
    const rows=await env.SCREENING.prepare("SELECT record_id FROM screening_decisions WHERE json_extract(value,'$.decision')='exclude' UNION SELECT record_id FROM fulltext_decisions WHERE json_extract(value,'$.decision')='exclude'").all();
    for(const row of rows.results)delete data.papers[row.record_id];
    return Response.json(data,{headers:response.headers});
   }
   const id=url.searchParams.get('id');
   const exclusions=await liveExclusions(env.SCREENING,id);
   if(exclusions.length){
    for(const row of exclusions)await syncOaDecisions(env.PRIVATE,row.reviewer,[JSON.parse(row.value)]);
    const headers={'Cache-Control':'private, no-store','X-Robots-Tag':'noindex'};
    if(url.searchParams.get('file')==='1')return new Response('Copy removed after exclusion.',{status:404,headers});
    return Response.json({id,status:'excluded'},{headers});
   }
   return serveOpenAccess(request,env.PRIVATE);
  }
  if(!['GET','HEAD'].includes(request.method))return new Response('Method not allowed',{status:405});
  if(url.pathname==='/records-monthly.json')return Response.json((await monthlyRecords(env.PRIVATE)).sort((a,b)=>String(b.discovered_at||'').localeCompare(String(a.discovered_at||''))),{headers:{'Cache-Control':'no-store'}});
  if(url.pathname==='/records.json'){
   const manifest=await env.PRIVATE.get('screening/records.json');
   if(!manifest)return new Response('Records unavailable',{status:503});
   return Response.json(await monthlyManifest(env.PRIVATE,await manifest.json()),{headers:{'Cache-Control':'no-store'}});
  }
  if(/^\/records(?:-\d{3})?\.json$/.test(url.pathname)){
   const object=await env.PRIVATE.get('screening'+url.pathname);
   if(!object)return new Response('Screening records unavailable',{status:404});
   return new Response(request.method==='HEAD'?null:object.body,{headers:{'Content-Type':'application/json','Cache-Control':'no-store'}});
  }
  return env.ASSETS.fetch(request);
 }
};
