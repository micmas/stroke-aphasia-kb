export function monthlyMessage(history){
 const latest=history.runs?.[0];if(!latest)throw Error('No delivered monthly report');
 const runs=history.runs.filter(r=>r.month===latest.month);
 const counts=Object.fromEntries(['aphasia','dysphagia','practice'].map(ch=>[ch,runs.reduce((sum,r)=>sum+(r.chapters[ch]?.added||0),0)]));
 return {month:latest.month,body:[`Monthly literature update — ${latest.month}`,'',`${Object.values(counts).reduce((a,b)=>a+b,0)} new papers added to screening.`,...Object.entries(counts).map(([ch,n])=>`${ch}: ${n} new papers.`),'',`Last delivery: ${latest.date}. ${latest.failed_searches} searches failed in that run.`,latest.scope,'New papers appear first in title/abstract screening. Local models provide suggestions when your Mac and Ollama are available; human screening remains required.','','Coverage: https://stroke-kb.app/aphasia/#/coverage','Aphasia screening: https://review.aphasia-kb.app/#/screen/ta','Dysphagia screening: https://review.dysphagia-kb.app/#/screen/ta','Practice screening: https://review.stroke-kb.app/',`Run details: https://github.com/micmas/stroke-aphasia-kb/actions/runs/${latest.run_id}`].join('\n')};
}
export async function sendMonthly(env,send,fetcher=fetch,now=new Date()){
 // Poll after month-end searches. A failed/missing delivery never masquerades as zero.
 const response=await fetcher('https://raw.githubusercontent.com/micmas/stroke-aphasia-kb/main/explorer/monthly-search.json',{headers:{'Cache-Control':'no-cache'}});
 if(!response.ok)throw Error('Monthly delivery report unavailable');
 const message=monthlyMessage(await response.json());
 // Use numeric parts independently of locale punctuation.
 const parts=new Intl.DateTimeFormat('en',{timeZone:'Australia/Brisbane',year:'numeric',month:'2-digit'}).formatToParts(now);
 const current=parts.find(p=>p.type==='year').value+'-'+parts.find(p=>p.type==='month').value;
 if(message.month!==current)return {sent:false,reason:'No delivery this month'};
 const key=`monthly/email/${message.month}.json`;
 if(await env.REPORTS.head(key))return {sent:false,reason:'Already sent'};
 await send(message);
 await env.REPORTS.put(key,JSON.stringify({sent_at:now.toISOString(),to:env.MONTHLY_TO,month:message.month}));
 return {sent:true};
}
