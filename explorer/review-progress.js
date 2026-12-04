// Shared across chapter Coverage pages. Only aggregate data crosses the public API.
export const REVIEW_STAGES=[['awaiting_review','Awaiting a submitted human assessment'],['in_progress','Human review in progress (synced)'],['assessment_submitted','Human assessment submitted'],['approval_requested','Approval submitted; awaiting application'],['needs_attention','Conflicting assessments']];
const el=(tag,attrs={},...kids)=>{const n=document.createElement(tag);for(const [k,v]of Object.entries(attrs))if(k==='text')n.textContent=v;else n.setAttribute(k,v);for(const x of kids.flat())if(x!=null)n.append(x);return n;};
export function progressChart(data){
 const box=el('div',{class:'review-progress-chart',role:'img','aria-label':'Draft review progress. '+REVIEW_STAGES.map(([k,label])=>`${label}: ${data[k]}`).join('. ')});
 const maximum=Math.max(1,...REVIEW_STAGES.map(([k])=>data[k]||0));
 for(const [key,label] of REVIEW_STAGES)box.append(el('div',{class:'review-progress-row'},el('span',{text:label}),el('span',{class:'review-progress-track'},el('span',{class:'review-progress-bar',style:`width:${100*(data[key]||0)/maximum}%`})),el('strong',{text:String(data[key]??'—')})));
 return box;
}
export function liveReviewProgress(chapter='aphasia'){
 const status=el('p',{class:'small muted',role:'status',text:'Loading current saved review progress…'}),body=el('div');
 const refresh=el('button',{type:'button',class:'btn',text:'Refresh progress'});
 const section=el('section',{class:'live-review-progress'},el('h2',{text:'Live review progress'}),
  el('p',{class:'small',text:'All active chapter drafts are awaiting final approval, including those not yet opened by a human. This graph counts drafts, not papers; the paper-list filters below do not change it. Human-review stages reflect synced progress and submitted assessments, not model extraction or source checks.'}),body,status,refresh);
 let timer,busy=false,last;
 async function update(){
  clearTimeout(timer);if(!section.isConnected||busy)return;busy=true;
  try{
   const r=await fetch(`https://stroke-kb.app/api/review-progress/${chapter}`,{cache:'no-store'});if(!r.ok)throw new Error();const data=await r.json();last=data;
   body.replaceChildren(...[el('p',{class:'notice',text:data.total_drafts==null?'Draft queue not yet reported.':`${data.total_drafts.toLocaleString()} extracted drafts awaiting final approval${data.draft_papers==null?'':` across ${data.draft_papers} papers`}.`}),data.total_drafts==null?el('p',{text:'Draft review totals have not yet been reported.'}):progressChart(data),
    el('p',{class:'small',text:'Work saved in an older or offline review tab may not be synced yet. Open the current review workspace to sync progress. A zero here means no matching online records, not no extracted drafts or no browser-saved work.'}),
    el('p',{class:'small',text:`${data.total_drafts??'Unreported'} draft files · ${data.approved_findings??'Unreported'} approved findings in the latest KB snapshot · ${data.approved_papers??'Unreported'} papers with approved findings.`}),
    data.browser_work_drafts!=null?el('p',{class:'small',text:`${data.browser_work_drafts} active drafts have browser-saved work synced. A draft may also have an earlier submitted assessment or approval request.`}):null,
    data.outdated_browser_work?el('p',{class:'notice',text:`${data.outdated_browser_work} browser-saved reviews belong to changed or retired draft versions. They are retained for comparison, but are not current assessments or approvals. Load the current review library before continuing.`}):null,
    data.outdated_submissions?el('p',{class:'small',text:`${data.outdated_submissions} older submitted reviews refer to changed or no-longer-active drafts; they are excluded from this active queue.`}):null,
    chapter==='aphasia'?el('p',{class:'small',text:`${data.screening_awaiting_application} saved screening decisions awaiting application. Approval requests are checked by the apply job before promotion; the public evidence graphs update after the site rebuild.`}):el('p',{class:'small',text:'Saved approval assessments remain separate from KB publication.'})].filter(Boolean));
   status.textContent=`Checked ${new Date(data.checked_at).toLocaleTimeString()}. Refreshes every 30 seconds while open. Data snapshot: ${data.kb_snapshot_at?new Date(data.kb_snapshot_at).toLocaleString():'not yet reported'}.`;
  }catch{status.textContent=last?'Live update unavailable. Showing the last successfully loaded counts; they may be out of date.':'Live review progress is unavailable. Missing counts do not mean zero.';}
  finally{busy=false;if(section.isConnected)timer=setTimeout(update,30000);}
 }
 refresh.onclick=update;setTimeout(update,0);return section;
}
