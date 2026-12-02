// Shared across chapter Coverage pages. Only aggregate data crosses the public API.
export const REVIEW_STAGES=[['awaiting_review','Awaiting assessment'],['in_progress','Saved work in progress'],['assessment_submitted','Assessment submitted'],['approval_requested','Approval requested'],['needs_attention','Conflicting assessments']];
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
  el('p',{class:'small',text:'Saved reviews update here without waiting for publication. Unsent browser edits are not counted. Each draft appears in one stage; a submitted assessment or approval request is not an approved KB finding.'}),body,status,refresh);
 let timer,busy=false,last;
 async function update(){
  clearTimeout(timer);if(!section.isConnected||busy)return;busy=true;
  try{
   const r=await fetch(`https://stroke-kb.app/api/review-progress/${chapter}`,{cache:'no-store'});if(!r.ok)throw new Error();const data=await r.json();last=data;
   body.replaceChildren(data.total_drafts==null?el('p',{text:'Draft review totals have not yet been reported.'}):progressChart(data),
    el('p',{class:'small',text:`${data.total_drafts??'Unreported'} draft reviews · ${data.approved_findings??'Unreported'} approved findings in the latest KB snapshot · ${data.approved_papers??'Unreported'} papers with approved findings.`}),
    chapter==='aphasia'?el('p',{class:'small',text:`${data.screening_awaiting_application} saved screening decisions awaiting application. Approval requests are checked by the apply job before promotion; the public evidence graphs update after the site rebuild.`}):el('p',{class:'small',text:'Saved approval assessments remain separate from KB publication.'}));
   status.textContent=`Checked ${new Date(data.checked_at).toLocaleTimeString()}. Refreshes every 30 seconds while open. KB snapshot: ${data.kb_snapshot_at?new Date(data.kb_snapshot_at).toLocaleString():'not yet reported'}.`;
  }catch{status.textContent=last?'Live update unavailable. Showing the last successfully loaded counts; they may be out of date.':'Live review progress is unavailable. Missing counts do not mean zero.';}
  finally{busy=false;if(section.isConnected)timer=setTimeout(update,30000);}
 }
 refresh.onclick=update;setTimeout(update,0);return section;
}
