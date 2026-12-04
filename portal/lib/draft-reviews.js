// Version-bound assessments. Publication happens only at the canonical GitHub boundary.
import {flushSubmissions} from "./chapter-submissions.js";
import { claimRequirements, clinicalClaimProblems } from '../web/clinical-claim.js';
const plain=x=>Boolean(x&&typeof x==='object'&&!Array.isArray(x));
const text=(x,max=12000)=>typeof x==='string'&&x.length<=max;
export function validateReview(review, finding, binding, approver){
 if(!plain(review)||review.digest!==binding.digest)return 'The source version changed. Reload before sending.';
 if(!['','approve','agree_defer','reject'].includes(review.verdict)||!text(review.rationale||''))return 'Invalid overall assessment.';
 if(!plain(review.findings)||Object.keys(review.findings).some(id=>id!==finding.id))return 'Unknown finding.';
 if(!Array.isArray(review.marks)||review.marks.length>100||review.marks.some(m=>!text(m.quote)||!m.quote.trim()||!Number.isInteger(m.page)||m.page<1||!text(m.note||'')))return 'Invalid source mark.';
 const r=review.findings[finding.id]||{};
 if(!['','agree','disagree','unsure'].includes(r.verdict||'')||!text(r.concern||'')||(r.verdict==='disagree'&&!r.concern?.trim()))return 'Give a reason for disagreeing.';
 if(!plain(r.edits||{})||Object.keys(r.edits||{}).some(k=>!['claim','target','target_kind','direction','relationship','strength','outcome_measurement'].includes(k)))return 'Invalid correction field.';
 for(const [key,value]of Object.entries(r.edits||{})){
  if(key==='outcome_measurement'){
   if(!plain(value)||!Array.isArray(value.instruments)||value.instruments.length>30||value.instruments.some(i=>!plain(i)||!text(i.name,1000))||['metric','note'].some(k=>value[k]!=null&&!text(value[k])))return 'Invalid measurement correction.';
  }else if(!text(value))return 'Invalid text correction.';
 }
 const count=finding.source_passages.length;
 const index=k=>/^\d+$/.test(k)&&Number(k)<count;
 if(!plain(r.passages||{})||Object.entries(r.passages||{}).some(([k,v])=>!index(k)||!['','fine','unsure','not_in_paper','wrong_page','does_not_support','truncated'].includes(v)))return 'Invalid passage check.';
 if(!plain(r.passageEdits||{})||Object.entries(r.passageEdits||{}).some(([k,p])=>!index(k)||!plain(p)||!text(p.quote)||!p.quote.trim()||!Number.isInteger(p.page)||p.page<1))return 'Invalid passage correction.';
 if(!Array.isArray(r.added||[])||(r.added||[]).some(p=>!plain(p)||!text(p.quote)||!p.quote.trim()||!Number.isInteger(p.page)||p.page<1))return 'Invalid added passage.';
 if(!plain(review.resolutions||{})||Object.entries(review.resolutions||{}).some(([id,x])=>!binding.obligations.includes(id)||!plain(x)||(x.confirmed!==undefined&&typeof x.confirmed!=='boolean')||!text(x.note||'')))return 'Invalid source-check resolution.';
 if(review.verdict==='approve'){
  if(!approver)return 'Only a registered approver can approve.';
  const requirement=claimRequirements(finding);
  const problems=clinicalClaimProblems(requirement?{clinical_claim_requirements:{[finding.id]:requirement}}:binding,review);
  if(problems.length)return problems.join(' ');
  if(r.verdict!=='agree'||review.marks.length||count===0||finding.source_passages.some((_,i)=>r.passages?.[i]!=='fine'))return 'Check every source passage and agree with the finding before approval. Resolve missing evidence first.';
  if(binding.obligations.some(id=>!review.resolutions?.[id]?.confirmed||!review.resolutions[id].note?.trim()))return 'Explain and confirm every unresolved source check before approval.';
 }
 return null;
}
export async function readPacket(bucket,path,assets=null){
 if(assets){
  const res=await assets.fetch(new Request("https://internal/chapter-library.json"));
  if(res.ok){const library=await res.json();
   const packet=library.packets.find(p=>p.bindings[path]);
   if(!packet)return null;
   const finding=packet.findings.find(f=>f.source_path===path);
   return finding&&! ["approved","rejected"].includes(finding.source_status)?{finding,binding:packet.bindings[path]}:null;
  }
 }
 const match=path.match(/^dysphagia\/(DYS_[a-f0-9]{16})\/(U\d+)$/);if(!match)return null;
 const index=await bucket.get('review-aids/index.json');if(!index)return null;
 const item=(await index.json()).papers.find(p=>p.id===match[1].replace('_','-'));
 if(!item?.packet||!/^\/review-aids\/[\w-]+\/DYS_[a-f0-9]{16}\/reviewer\.json$/.test(item.packet))return null;
 const object=await bucket.get(item.packet.slice(1)+'.gz');if(!object)return null;
 const packet=await new Response(object.body.pipeThrough(new DecompressionStream('gzip'))).json();
 const finding=packet.findings.find(f=>f.source_path===path),binding=packet.bindings[path];
 return finding&&binding?{finding,binding}:null;
}
export async function draftReviews(request,env,reviewer){
 const approvers=String(env.REVIEW_APPROVERS||'').split(',').map(x=>x.trim().toLowerCase()).filter(Boolean);
 const headers={'Cache-Control':'private, no-store'};
 try{
  if(request.method==='GET'){
   const rows=await env.SCREENING.prepare('SELECT path,revision,digest,value,updated_at FROM draft_review_state WHERE reviewer = ?').bind(reviewer.email).all();
   const submissions=await env.SCREENING.prepare('SELECT id,path,digest,created_at,receipt,last_error FROM chapter_review_outbox WHERE reviewer=? ORDER BY created_at').bind(reviewer.email).all();
   let outcomes=[];if(env.ASSETS){const res=await env.ASSETS.fetch(new Request('https://internal/chapter-library.json'));if(res.ok)outcomes=(await res.json()).receipts||[];}
   return Response.json({approvers,outcomes,submissions:submissions.results,reviews:Object.fromEntries(rows.results.map(row=>[row.path,{revision:row.revision,digest:row.digest,review:JSON.parse(row.value),updated_at:row.updated_at}]))},{headers});
  }
  if(request.method!=='POST')return new Response('Method not allowed',{status:405});
  if(request.headers.get('Origin')!==new URL(request.url).origin)return Response.json({error:'Save from the signed-in review site.'},{status:403,headers});
  const raw=await request.text();if(raw.length>200000)return Response.json({error:'Review too large.'},{status:413,headers});
  let body;try{body=JSON.parse(raw);}catch{return Response.json({error:'Invalid JSON.'},{status:400,headers});}
  if(!plain(body)||typeof body.path!=='string'||!Number.isSafeInteger(body.revision)||body.revision<0)return Response.json({error:'Invalid review version.'},{status:400,headers});
  const packet=await readPacket(env.PRIVATE,body.path,env.ASSETS);if(!packet)return Response.json({error:'The current draft was not found. Reload.'},{status:404,headers});
  if(body.review?.digest!==packet.binding.digest)return Response.json({error:'This draft changed. Reload; your earlier browser copy is retained.'},{status:409,headers});
  const error=validateReview(body.review,packet.finding,packet.binding,approvers.includes(reviewer.email));if(error)return Response.json({error},{status:400,headers});
  const now=new Date().toISOString(),id=crypto.randomUUID(),value=JSON.stringify(body.review);
  const statements=[
   env.SCREENING.prepare(`INSERT INTO draft_review_state (reviewer,path,revision,digest,value,updated_at,write_id)
    SELECT ?,?,1,?,?,?,? WHERE ? = 0 OR EXISTS (SELECT 1 FROM draft_review_state WHERE reviewer=? AND path=? AND revision=?)
    ON CONFLICT(reviewer,path) DO UPDATE SET revision=draft_review_state.revision+1,digest=excluded.digest,value=excluded.value,updated_at=excluded.updated_at,write_id=excluded.write_id WHERE draft_review_state.revision=?`)
    .bind(reviewer.email,body.path,packet.binding.digest,value,now,id,body.revision,reviewer.email,body.path,body.revision,body.revision),
   env.SCREENING.prepare(`INSERT INTO draft_review_events (id,reviewer,path,digest,revision,value,saved_at) SELECT write_id,reviewer,path,digest,revision,value,updated_at FROM draft_review_state WHERE reviewer=? AND path=? AND write_id=?`).bind(reviewer.email,body.path,id)
  ];
  if(body.submit===true){
   const record={kind:'chapter_review',chapter:'dysphagia',id:body.path,review:body.review,
    submission_id:id,reviewer:reviewer.email,reviewer_name:reviewer.name,submitted:now,portal:1};
   statements.push(env.SCREENING.prepare(`INSERT INTO chapter_review_outbox (id,reviewer,path,digest,record,created_at)
    SELECT ?,?,?,?,?,? WHERE EXISTS (SELECT 1 FROM draft_review_state WHERE reviewer=? AND path=? AND write_id=?)`)
    .bind(id,reviewer.email,body.path,packet.binding.digest,JSON.stringify(record),now,reviewer.email,body.path,id));
  }
  const result=await env.SCREENING.batch(statements);
  if(!result[0].meta.changes)return Response.json({error:'Another tab saved this review. Reload before sending; your browser copy is retained.'},{status:409,headers});
  if(body.submit===true)await flushSubmissions(env,id);
  const submission=body.submit===true?await env.SCREENING.prepare('SELECT id,receipt,last_error FROM chapter_review_outbox WHERE id=?').bind(id).first():null;
  return Response.json({ok:true,submission,revision:body.revision+1,digest:packet.binding.digest,review:body.review,updated_at:now,published:false},{headers});
 }catch{return Response.json({error:'Could not save or load this review. Your browser copy is retained.'},{status:503,headers});}
}
