// Report only whether this browser has work; sending an assessment remains explicit.
export function hasReviewWork(r){
 if(!r)return false;
 if(r.blocker_ack?.note||r.blocker_ack?.confirmed||r.verdict||r.rationale||r.marks?.length||Object.values(r.comments||{}).some(Boolean)||Object.values(r.resolutions||{}).some(x=>x.confirmed||x.note))return true;
 return Object.values(r.findings||{}).some(f=>f.verdict||f.concern||Object.values(f.passages||{}).some(Boolean)||Object.keys(f.passageEdits||{}).length||f.added?.length||Object.keys(f.edits||{}).length);
}
export function workReporter({api,store,onStatus=()=>{}}){
 const client=store.get('coverage:client',null)||crypto.randomUUID();store.set('coverage:client',client);
 const pending=new Map();let timer,busy=false;
 async function flush(){
  clearTimeout(timer);if(busy||!pending.size)return;busy=true;
  const batch=[...pending.values()].slice(0,50);
  try{await api('work-progress',{method:'POST',body:JSON.stringify({client,work:batch})});for(const r of batch)if(pending.get(r.id)===r)pending.delete(r.id);onStatus('Coverage updated. Use Save work to back up unfinished edits, or Submit review to send an assessment.');}
  catch{onStatus('Progress not synced yet. Your browser copy is retained; Coverage may undercount work in progress.');}
  finally{busy=false;if(pending.size)timer=setTimeout(flush,5000);}
 }
 return {queue(id,r){const work=progressMarker(id,r);if(!work)return;pending.set(id,work);onStatus('Saving progress to Coverage…');clearTimeout(timer);timer=setTimeout(flush,700);},flush};
}

export function progressMarker(id,r){const source=hasReviewWork(r)?r:hasReviewWork(r?.previous)?r.previous:r;return source?.digest?{id,digest:source.digest,active:hasReviewWork(source)}:null;}
