import {element as el} from './chapter-presentation.js';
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
   const data=await response.json(),latest=data.runs[0],part=latest?.chapters[chapter];
   if(!part){status.textContent='No monthly search delivery reported for this chapter.';return;}
   const count=data.runs.filter(r=>r.month===latest.month).reduce((n,r)=>n+(r.chapters[chapter]?.added||0),0);
   status.textContent=`${count} new papers added to screening in ${latest.month}; ${part.total_added} added since monitoring began. Last delivery: ${new Date(latest.date).toLocaleString()}. New papers appear first in title/abstract screening. These are candidates, not included studies.`;
   const list=el('ul');
   for(const row of part.searches)list.append(el('li',{text:`${row.database} / ${row.strategy||'saved alerts'}: ${row.status==='blocked'?'Automatic import not connected':row.status}${row.hits==null?'':` · ${row.hits} matching references`}${row.error?' · Search failed; previous state retained':''}`}));
   box.replaceChildren(el('summary',{text:'Monthly search updates'}),status,el('p',{class:'small',text:latest.scope}),list);
  }catch{status.textContent='Monthly search updates could not be loaded. Missing totals do not mean zero.';}
  finally{timer=setTimeout(refresh,60000);}
 }
 setTimeout(refresh,0);return box;
}
