export function selectedResolutions(bound, review) {
  return (bound?.obligations || []).filter(id => review.resolutions?.[id]?.confirmed
    && review.resolutions[id].note?.trim()).map(id => ({ id, confirmed: true, note: review.resolutions[id].note.trim() }));
}

export function approvalReadiness(bound, review, authorised) {
  const resolved = new Set(authorised ? selectedResolutions(bound, review).map(x => x.id) : []);
  const remaining = (bound?.obligations || []).filter(id => !resolved.has(id));
  const clinicalProblems = clinicalClaimProblems(bound, review);
  const t = bound?.triage, ack = review.blocker_ack;
  const blockerMissing = t?.state === 'focused_1' && (!authorised || !t.verified || !ack || ack.code !== t.blockers?.[0]?.code || !t.blockers?.[0]?.fingerprint || ack.fingerprint !== t.blockers[0].fingerprint || ack.confirmed !== true || !ack.note?.trim() || ack.note.length > 2000);
  return { remaining, clinicalProblems, blocked: blockerMissing || clinicalProblems.length > 0 || remaining.length > 0 || Boolean(review.marks?.length) || Boolean(bound?.approval_requires_passages && (!authorised || Object.entries(bound.passage_counts||{}).some(([id,n])=>n===0 || Array.from({length:n},(_,i)=>review.findings?.[id]?.passages?.[i]).some(x=>x!=='fine')))) };
}
import { clinicalClaimProblems } from './clinical-claim.js';
