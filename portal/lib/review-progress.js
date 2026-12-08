import {readWorkProgress} from './work-progress.js';
// Private source records in; public counts only out. A submitted approval is not publication.
export const recordKey = r => [r.kind,r.id,r.reviewer,r.submitted].join('\n');
export function progressRecords(records) {
 const relevant=records.filter(r=>['verdict','resolve','edit','mark','screen'].includes(r.kind));
 return relevant.map(r=>({kind:r.kind,id:r.id,reviewer:r.reviewer,submitted:r.submitted,
  draft_digest:r.draft_digest || relevant.find(x=>x.id===r.id&&x.draft_digest)?.draft_digest,
  verdict:r.verdict,stage:r.stage,decision:r.decision,
  per_finding:(r.per_finding||[]).map(f=>({id:f.id,verdict:f.verdict}))}));
}
export async function saveProgress(bucket, records) {
 if(!bucket || !records.length)return;
 const rows=progressRecords(records);if(!rows.length)return;
 const bytes=new TextEncoder().encode(JSON.stringify(rows));
 const hash=[...new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))].map(b=>b.toString(16).padStart(2,'0')).join('');
 await bucket.put(`coverage/events/${hash}.json`,JSON.stringify(rows),{httpMetadata:{contentType:'application/json'}});
}
export function reviewSummary(baseline, events=[]) {
 const settled=new Set(baseline.settled||[]), drafts=new Map((baseline.drafts||[]).map(d=>[d.id,d]));
 const latest=new Map(), screening=new Set(), outdated=new Set(), outdatedWork=new Set();let updated=baseline.updated_at;
 for(const r of [...(baseline.records||[]),...events].sort((a,b)=>String(a.submitted).localeCompare(String(b.submitted)))){
  if(settled.has(recordKey(r)))continue;
  if(r.submitted>updated)updated=r.submitted;
  if(r.kind==='screen'){screening.add(`${r.id}:${r.stage}`);continue;}
  const d=drafts.get(r.id);if(!d || r.draft_digest!==d.digest){if(r.kind==='verdict')outdated.add(r.id);if(r.kind==='work')outdatedWork.add(r.id);continue;}
  const key=[r.id,r.reviewer,r.kind].join('\n');
  if(!latest.has(key)||String(r.submitted)>=String(latest.get(key).submitted)){
   const previous=latest.get(key);
   const per=new Map((previous?.per_finding||[]).map(f=>[f.id,f]));for(const f of r.per_finding||[])if(f.verdict)per.set(f.id,f);
   latest.set(key,{...r,per_finding:[...per.values()]});
  }
 }
 const counts={awaiting_review:0,in_progress:0,assessment_submitted:0,approval_requested:0,needs_attention:0};
 for(const d of drafts.values()){
  const rows=[...latest.values()].filter(r=>r.id===d.id), verdicts=rows.filter(r=>r.kind==='verdict');
  const complete=verdicts.filter(r=>d.findings.length && d.findings.every(id=>r.per_finding?.some(f=>f.id===id&&['agree','disagree','unsure'].includes(f.verdict))));
  const approvals=complete.filter(r=>r.verdict==='approve'&&(baseline.approvers||[]).includes(r.reviewer)&&r.per_finding.every(f=>f.verdict==='agree'));
  const rejected=complete.some(r=>r.verdict==='reject');
  const status=approvals.length&&rejected?'needs_attention':approvals.length?'approval_requested':complete.length?'assessment_submitted':rows.length?'in_progress':'awaiting_review';
  counts[status]++;
 }
 return {outdated_browser_work:outdatedWork.size,browser_work_drafts:new Set([...latest.values()].filter(r=>r.kind==='work').map(r=>r.id)).size,outdated_submissions:outdated.size,draft_papers:baseline.draft_papers??null, browser_work_scope:'synced browsers only', updated_at:updated,checked_at:new Date().toISOString(),total_drafts:baseline.drafts?drafts.size:null,...counts,
  screening_awaiting_application:screening.size,approved_findings:baseline.approved_findings??null,approved_papers:baseline.approved_papers??null,
  approved_by_kind:baseline.approved_by_kind?Object.fromEntries(['human','automatic','unreported'].map(k=>[k,baseline.approved_by_kind[k]??null])):null,
  kb_snapshot_at:baseline.updated_at,chapter:baseline.chapter};
}
export async function aphasiaProgress(bucket){
 const object=await bucket.get('coverage/baseline.json');if(!object)throw new Error('No source baseline');
 const baseline=await object.json();let cursor,events=[];
 do {const page=await bucket.list({prefix:'coverage/events/',cursor});
  for(let i=0;i<page.objects.length;i+=20){const rows=await Promise.all(page.objects.slice(i,i+20).map(async x=>{const obj=await bucket.get(x.key);return obj?obj.json():[];}));events.push(...rows.flat());}
  cursor=page.truncated?page.cursor:undefined;
 }while(cursor);
 return reviewSummary(baseline,[...events,...await readWorkProgress(bucket)]);
}
export async function chapterReviewProgress(db,bucket,chapter){
 const obj=await bucket.get('review-aids/index.json');const index=obj?await obj.json():null;
 let baseline={chapter,updated_at:index?.updated_at||new Date().toISOString(),approved_findings:null,approved_papers:null,draft_papers:index?.papers?.length??null,approvers:[],drafts:null};
 const canonical=await bucket.get('coverage/chapter-baseline.json');
 if(canonical)baseline=await canonical.json();
 if(!canonical&&!index?.papers?.some(p=>p.packet))return reviewSummary(baseline);
 if(!canonical){
 const packets=await Promise.all(index.papers.filter(p=>p.packet).map(async p=>{
  if(!/^\/review-aids\/[\w-]+\/DYS_[a-f0-9]{16}\/reviewer\.json$/.test(p.packet))throw new Error('Invalid packet');
  const source=await bucket.get(p.packet.slice(1)+'.gz');return new Response(source.body.pipeThrough(new DecompressionStream('gzip'))).json();
 }));
 baseline.drafts=packets.flatMap(p=>Object.entries(p.bindings).map(([id,b])=>({id,digest:b.digest,findings:b.findings})));
 }
 const rows=await db.prepare('SELECT path,reviewer,value,updated_at FROM draft_review_state').all();
 // The private save endpoint already validates approval permission. Do not expose identities.
 if(!canonical)baseline.approvers=rows.results.map(r=>r.reviewer);
 const events=rows.results.map(r=>{const v=JSON.parse(r.value);return {id:r.path,reviewer:r.reviewer,submitted:r.updated_at,kind:v.verdict?'verdict':'resolve',draft_digest:v.digest,verdict:v.verdict,per_finding:Object.entries(v.findings||{}).map(([id,f])=>({id,verdict:f.verdict}))};});
 return reviewSummary(baseline,[...events,...await readWorkProgress(bucket)]);
}
