// Data adapter only: the queue, finding editor, source checks and PDF viewer are shared.
import { claimRequirements } from './clinical-claim.js';
export async function loadChapterDrafts(index, get = async url => {
 const r=await fetch(url,{cache:'no-store'});if(!r.ok)throw new Error('Could not load the current review packet. Reload to retry.');return r.json();
}){
 const packets=index.library ? (await get(index.library)).packets : await Promise.all(index.papers.filter(p=>p.packet).map(p=>get(p.packet)));

 const kb={findings:[],entries:{},citations:{}},bindings={},papers={};
 for(const packet of packets){
  if(packet.schema!=='shared-review-v1'||packet.chapter!=='dysphagia')throw new Error('Unexpected review packet');
  const p=packet.paper;kb.findings.push(...packet.findings.filter(f=>!['approved','rejected'].includes(f.source_status)));kb.citations[p.citation]=p.title;
  Object.assign(bindings,packet.bindings);papers[p.citation]={annotated:p.annotated_pdf||p.pdf,source:p.original_pdf||p.pdf,sha256:p.sha256,original:!p.annotated_pdf,annotation_passages_missed:p.annotation_passages_missed||0};
  // Also protect already uploaded packets; no data migration or review deletion.
  for (const f of packet.findings) {
    const requirements = claimRequirements(f);
    if (requirements && bindings[f.source_path]) bindings[f.source_path] = {
      ...bindings[f.source_path], clinical_claim_requirements: { ...bindings[f.source_path].clinical_claim_requirements, [f.id]: requirements }
    };
  }
 }
 return {kb,bindings,papers};
}
