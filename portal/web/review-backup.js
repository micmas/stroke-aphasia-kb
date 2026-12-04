// A recovery copy, never an approval or submission. Only this chapter's review
// records are exported; authentication and unrelated browser storage stay out.
export function browserReviewBackup(storage, prefix = '', reviewer = '') {
  const records = {}, errors = [];
  for (let i = 0; i < storage.length; i++) {
    const key = storage.key(i);
    if (!key?.startsWith(prefix)) continue;
    const name = key.slice(prefix.length);
    if (!['review:', 'review-backup:'].some(p => name.startsWith(p)) && name !== `sample-checks:v1:${reviewer.toLowerCase()}`) continue;
    try { records[name] = JSON.parse(storage.getItem(key)); }
    catch { errors.push(name); }
  }
  return {version: 1, purpose: 'recovery-only', records, errors};
}
