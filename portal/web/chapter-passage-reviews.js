// Adapt central chapter reviews to the shared Aphasia passage-restoration logic.
// This restores text/page checks only; it never copies a finding verdict or approval.
export function chapterPassageReviews(savedReviews,drafts,reviewer,bindings){
 const records=[];
 for(const [path,saved] of Object.entries(savedReviews||{})){
  const draft=drafts.find(d=>d.path===path),review=saved.review;
  if(!draft||!review)continue;
  // Indices are meaningful only for the saved packet version. A changed packet
  // needs its old source snapshot; never attach an old edit to a new passage.
  if(!bindings?.[path]?.digest || bindings[path].digest!==(saved.digest||review.digest))continue;
  const submitted=saved.updated_at||saved.saved_at;
  if(!submitted)continue;
  const base={id:path,reviewer,submitted};
  const per_finding=[];
  for(const f of draft.findings){
   const checked=review.findings?.[f.id];if(!checked)continue;
   per_finding.push({id:f.id,passages:checked.passages||{}});
   const passages_edited=Object.entries(checked.passageEdits||{}).filter(([i])=>f.source_passages?.[Number(i)]).map(([i,p])=>({index:Number(i),old:f.source_passages[Number(i)],new:p}));
   if(passages_edited.length)records.push({...base,kind:'edit',finding:f.id,passages_edited});
  }
  records.push({...base,kind:'verdict',draft_digest:saved.digest||review.digest,per_finding});
 }
 return records;
}
