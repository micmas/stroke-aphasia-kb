import {element as el} from './chapter-presentation.js';
const NAMES={pubmed:'PubMed',scopus:'Scopus',embase:'Embase',web_of_science:'Web of Science',cinahl:'CINAHL',psycinfo:'APA PsycINFO',medline:'MEDLINE (EBSCOhost)',central:'Cochrane CENTRAL',cdsr:'Cochrane reviews'};
const day=value=>String(value||'').slice(0,10);
const GAPS={draft:'draft translation, not validated or saved',not_set_up:'no saved alert',missing:'no search defined',expired:'saved alert expired',failed:'last run failed',not_run:'no completed run recorded'};
const SEARCHED=['active','connected','configured'];
// The common-core statement for one chapter (coverage_policy in screening/monthly-alerts.json).
// A core database counts only when every one of its searches is running; a report without the
// audit, or an alert that has expired since it was written, is never read as full coverage.
export function coreCoverage(coverage,chapter,today=new Date().toISOString().slice(0,10)){
 const part=coverage?.chapters?.[chapter];
 if(!part?.databases?.length)return 'Core database coverage has not been audited in this report. Do not assume every core database is searched for this chapter.';
 const gaps=[];let searched=0,waiting=0;
 for(const entry of part.databases){
  const states=entry.searches.map(c=>c.state==='active'&&c.expires&&c.expires<today?'expired':c.state);
  const bad=[...new Set(states.filter(s=>!SEARCHED.includes(s)))];
  if(!entry.searches.length)bad.push('missing');
  if(bad.length)gaps.push(`${NAMES[entry.database]||entry.database} (${bad.map(s=>GAPS[s]||s).join('; ')})`);else searched++;
  waiting+=entry.searches.filter(c=>c.received===false).length;
 }
 const names=part.databases.map(d=>NAMES[d.database]||d.database).join(', ');
 return (gaps.length?`Core databases: INCOMPLETE. ${searched} of ${part.databases.length} are searched for this chapter. Not searched: ${gaps.join(', ')}.`
  :`Core databases: all ${searched} are searched for this chapter (${names}).`)+(waiting?` ${waiting} saved alerts have not delivered yet, so their set-up is unconfirmed.`:'');
}
// What Coverage says for one chapter. Pure, so the wording can be checked without a page.
export function monthlyCoverage(data,chapter){
 const runs=data.runs||[],latest=runs[0],part=latest?.chapters?.[chapter];
 if(!part)return null;
 const month=runs.filter(r=>r.month===latest.month);
 const count=month.reduce((n,r)=>n+(r.chapters?.[chapter]?.added||0),0);
 const pdfs=month.map(r=>r.chapters?.[chapter]?.pdf).filter(Boolean),sum=k=>pdfs.reduce((n,p)=>n+(p[k]||0),0);
 // The newest result of each search across all runs, by its own timestamp (not by the order it
 // was stored in): a daily alert run must not hide the monthly PubMed run, and an older alert
 // filed late must not replace a newer one.
 const time=row=>{const t=Date.parse(row.date);return Number.isNaN(t)?-Infinity:t;};
 const newest=new Map(),partial=new Map(),exported=new Map();
 for(const run of runs)for(const row of run.chapters?.[chapter]?.searches||[]){
  const key=row.alert_id?`alert:${row.alert_id}`:`${row.database}/${row.strategy||''}`;
  if(!newest.has(key)||time(row)>time(newest.get(key)))newest.set(key,row);
  if(!row.alert_id)continue;
  // An alert that once listed only some of its records stays partial until a complete
  // manual export for it arrives: a later complete email does not bring the missing records.
  const mark=row.truncated?partial:row.via==='export'?exported:null;
  if(mark&&(!mark.has(key)||time(row)>time(mark.get(key))))mark.set(key,row);
 }
 const owed=key=>{const p=partial.get(key),e=exported.get(key);return p&&!(e&&time(e)>=time(p))?p:null;};
 const registry=(data.alerts||[]).filter(a=>a.chapter===chapter),covered=new Set(registry.map(a=>a.database));
 const rows=[];
 for(const [key,row] of newest){
  if(key.startsWith('alert:'))continue;
  if(row.status==='blocked'){if(!covered.has(row.database))rows.push(`${NAMES[row.database]||row.database} / saved alerts: Automatic import not connected`);continue;}
  const reconciliation=row.reconciliation?` · ${row.staged_unique} checked against the KB; ${row.reconciled_added??'unknown'} missing records admitted`:row.status==='baseline'?' · identifier baseline only; historical results were not reconciled with the KB':'';
  rows.push(`${NAMES[row.database]||row.database} / ${row.strategy}: ${row.status}${row.hits==null?'':` · ${row.hits} matching references`}${reconciliation}${row.error?' · Search failed; previous state retained':` · ${day(row.date)}`}`);
 }
 // Subscription databases: status comes from the saved-alert registry and the alerts received so far.
 for(const alert of registry){
  const row=newest.get(`alert:${alert.id}`),due=owed(`alert:${alert.id}`);
  const status=alert.status==='draft'?'draft':alert.status!=='active'?'not set up':!row?'awaiting first alert':due?'partial — full export needed':'connected';
  const since=due&&due!==row?` · partial alert of ${day(due.date)} still needs its full export`:'';
  const detail=!row||alert.status!=='active'?'':` · ${row.retrieved} records${row.truncated&&row.hits?` of ${row.hits}`:''} received ${day(row.date)}${since}`;
  rows.push(`${NAMES[alert.database]||alert.database} / ${alert.strategy}: ${status}${detail}`);
 }
 return {core:coreCoverage(data.coverage,chapter),status:`${count} new papers added to screening in ${latest.month}; ${part.total_added} added since monitoring began. Last delivery: ${new Date(latest.date).toLocaleString()}.${pdfs.length?` Open-access PDFs: ${sum('available')} saved of ${sum('attempted')} checked.`:''} New papers appear first in title/abstract screening. These are candidates, not included studies.`,scope:latest.scope,rows};
}
export function monthlySearchProgress(chapter){
 const status=el('p',{class:'small muted',text:'Loading monthly search updates…'});
 const box=el('details',{},el('summary',{text:'Monthly search updates'}),status);
 let timer;
 async function refresh(){
  if(!box.isConnected)return;
  try{
   const response=await fetch(new URL('./monthly-search.json',import.meta.url),{cache:'no-store'});
   if(response.status===404){status.textContent='No automated search delivery has been recorded yet.';return;}
   if(!response.ok)throw Error();
   const view=monthlyCoverage(await response.json(),chapter);
   if(!view){status.textContent='No monthly search delivery reported for this chapter.';return;}
   status.textContent=view.status;
   const list=el('ul');
   for(const text of view.rows)list.append(el('li',{text}));
   box.replaceChildren(el('summary',{text:'Monthly search updates'}),status,el('p',{class:'small',text:view.core}),el('p',{class:'small',text:view.scope}),list);
  }catch{status.textContent='Monthly search updates could not be loaded. Missing totals do not mean zero.';}
  finally{timer=setTimeout(refresh,60000);}
 }
 setTimeout(refresh,0);return box;
}
