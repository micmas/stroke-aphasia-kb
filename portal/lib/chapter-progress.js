// Public aggregate counts only: never expose identities, titles, notes or source text.
export function summarise(rows){
 const groups=new Map();
 for(const row of rows){const d=JSON.parse(row.value);if(!groups.has(row.record_id))groups.set(row.record_id,[]);groups.get(row.record_id).push(d);}
 const counts={screened:0,include:0,exclude:0,unsure:0,conflicts:0,reasons:{}};
 for(const list of groups.values()){
  const active=list.filter(d=>['include','exclude','unsure'].includes(d.decision));if(!active.length)continue;
  counts.screened++;
  const choices=new Set(active.map(d=>d.decision));const decision=choices.size>1?'unsure':active[0].decision;
  counts[decision]++;if(choices.size>1)counts.conflicts++;
  if(decision==='exclude'){const reasons=new Set(active.map(d=>d.reason||'unspecified'));const candidate=reasons.size===1?[...reasons][0]:'multiple_reasons';const reason=['wrong_population','wrong_condition','wrong_question','wrong_publication_type','outside_date_range','duplicate','other','unspecified','multiple_reasons'].includes(candidate)?candidate:'other';counts.reasons[reason]=(counts.reasons[reason]||0)+1;}
 }
 return counts;
}
export async function chapterProgress(db,bucket,chapter){
 const queries=chapter==='practice'?['title_abstract','full_text'].map(stage=>db.prepare('SELECT record_id,value FROM practice_decisions WHERE stage = ?').bind(stage)):[db.prepare('SELECT record_id,value FROM screening_decisions'),db.prepare('SELECT record_id,value FROM fulltext_decisions')];
 const [ta,ft]=await db.batch(queries);
 // Full-text results count only while the current title/abstract decision is included.
 const eligible=new Set();
 const byId=new Map();for(const row of ta.results){if(!byId.has(row.record_id))byId.set(row.record_id,[]);byId.get(row.record_id).push(row);}
 for(const [id,rows]of byId)if(summarise(rows).include===1)eligible.add(id);
 const index=await bucket.get('review-aids/index.json');const aids=index?await index.json():null;
 return {updated_at:new Date().toISOString(),title_abstract:summarise(ta.results),full_text:summarise(ft.results.filter(r=>eligible.has(r.record_id))),review_aids:aids?new Set(aids.papers.map(p=>p.id)).size:null,review_aids_updated_at:aids?.updated_at||null,approved_findings:null};
}
