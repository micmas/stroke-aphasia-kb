// Data adapter only: the queue, finding editor, source checks and PDF viewer are shared.
export async function loadChapterDrafts(index, get = async url => {
 const r=await fetch(url,{cache:'no-store'});if(!r.ok)throw new Error('Could not load the current review packet. Reload to retry.');return r.json();
}){
 const packets=await Promise.all(index.papers.filter(p=>p.packet).map(p=>get(p.packet)));
 const kb={findings:[],entries:{},citations:{}},bindings={},papers={};
 for(const packet of packets){
  if(packet.schema!=='shared-review-v1'||packet.chapter!=='dysphagia')throw new Error('Unexpected review packet');
  const p=packet.paper;kb.findings.push(...packet.findings);kb.citations[p.citation]=p.title;
  Object.assign(bindings,packet.bindings);papers[p.citation]={annotated:p.pdf,sha256:p.sha256,original:true};
 }
 return {kb,bindings,papers};
}
