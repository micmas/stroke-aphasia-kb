export function chapterReviewLabel(path,saved,state){
 const outcomes=(state.chapterOutcomes||[]).filter(r=>r.path===path&&r.digest===saved.digest&&String(r.submitted||r.applied_at)>=String(saved.updated_at)).sort((a,b)=>String(a.applied_at).localeCompare(String(b.applied_at)));
 const outcome=outcomes.at(-1);
 if(outcome?.published)return 'Published in the KB';
 if(['stale','blocked'].includes(outcome?.status))return 'Needs attention: '+outcome.message;
 if(outcome?.rejected)return 'Rejected · removed from active drafts';
 const submission=saved.submission||(state.chapterSubmissions||[]).filter(r=>r.path===path&&r.digest===saved.digest&&String(r.created_at)>=String(saved.updated_at)).at(-1);
 if(submission?.last_error&&!submission.receipt)return 'Saved securely · GitHub delivery pending';
 if(saved.review.verdict==='approve')return submission?.receipt?'Approval submitted · publication pending':'Saved approval assessment · not submitted to GitHub';
 return outcome?'Review recorded · not approved':submission?.receipt?'Submitted to GitHub · not approved':'Saved assessment · not submitted to GitHub';
}
