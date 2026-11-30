export function selectedResolutions(bound, review) {
  return (bound?.obligations || []).filter(id => review.resolutions?.[id]?.confirmed
    && review.resolutions[id].note?.trim()).map(id => ({ id, confirmed: true, note: review.resolutions[id].note.trim() }));
}

export function approvalReadiness(bound, review, authorised) {
  const resolved = new Set(authorised ? selectedResolutions(bound, review).map(x => x.id) : []);
  const remaining = (bound?.obligations || []).filter(id => !resolved.has(id));
  return { remaining, blocked: remaining.length > 0 || Boolean(review.marks?.length) };
}
