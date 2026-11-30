// Reuse this reviewer's check of an identical sample field and source passage.
// This never sets finding verdicts or draft approval. No fuzzy population matching.
const stable = value => JSON.stringify(sort(value));
function sort(value) {
  if (Array.isArray(value)) return value.map(sort);
  if (value && typeof value === 'object') return Object.fromEntries(Object.keys(value).sort().map(k => [k, sort(value[k])]));
  return value;
}
const text = value => String(value ?? '').replace(/\s+/g, ' ').trim();
const reviewer = context => text(context.reviewer).toLowerCase();
const freshFinding = () => ({ verdict: '', concern: '', edits: {}, passages: {}, added: [] });

export function sampleCheckKey(draft, finding, passage, review, context) {
  if (!reviewer(context) || !context.digest || !draft.citation || passage?.supports !== 'sample'
      || !text(passage.quote) || !(Number(passage.page) > 0)
      || !finding.sample || Array.isArray(finding.sample) || typeof finding.sample !== 'object'
      || !Object.values(finding.sample).some(v => v !== null && v !== '' && v !== undefined)
      || Object.keys(review?.edits || {}).length || Object.keys(review?.passageEdits || {}).length || review?.added?.length) return null;
  const pdf = /^[a-f0-9]{16,64}$/i.test(context.pdfFingerprint || '') ? context.pdfFingerprint.toLowerCase() : null;
  return stable({ version: 1, reviewer: reviewer(context), citation: draft.citation,
    // Without a known PDF version, sharing is restricted to this exact draft.
    source: pdf || { path: draft.path, digest: context.digest },
    passage: { page: Number(passage.page), section: text(passage.section), quote: text(passage.quote), supports: 'sample' },
    scope: { sample: finding.sample, population: finding.population ?? null, cohort: finding.cohort ?? null,
      subgroup: finding.subgroup ?? null, analysis_sample: finding.analysis_sample ?? null,
      outcome_timing: finding.outcome_timing ?? null, validation: finding.validation ?? null,
      n_analysed: finding.lesion_mapping?.n_analysed ?? null,
      statistics_n: finding.statistics?.n ?? null, statistics_n_analysed: finding.statistics?.n_analysed ?? null } });
}

export function setPassageCheck(draft, finding, index, review, cache, context, value, now = new Date().toISOString()) {
  const fr = review.findings[finding.id] ||= freshFinding();
  fr.passages ||= {};
  const pk = String(index);
  const old = fr.sampleCheckSources?.[pk];
  const key = sampleCheckKey(draft, finding, finding.source_passages?.[index], fr, context);
  cache.checks ||= {};
  if (old && (!key || old.key !== key || value !== 'fine')) delete cache.checks[old.key];
  if (value !== 'fine' && key) delete cache.checks[key];
  if (fr.sampleCheckSources) delete fr.sampleCheckSources[pk];
  (fr.sampleCheckOverrides ||= {})[pk] = value !== 'fine';
  if (value) fr.passages[pk] = value;
  else delete fr.passages[pk];
  if (value === 'fine' && key) {
    const entry = { checked_by: reviewer(context), checked_at: now,
      source: { draft: draft.path, finding: finding.id, passage: pk, draft_digest: context.digest },
      pdf_fingerprint: context.pdfFingerprint || null };
    cache.checks[key] = entry;
    (fr.sampleCheckSources ||= {})[pk] = { key, mode: 'direct', ...entry };
  }
}

export function applySharedSampleChecks(draft, review, cache, context) {
  let changed = false;
  for (const finding of draft.findings) {
    const fr = review.findings[finding.id] ||= freshFinding();
    fr.passages ||= {};
    for (const [index, passage] of (finding.source_passages || []).entries()) {
      const pk = String(index);
      const key = sampleCheckKey(draft, finding, passage, fr, context);
      const prior = fr.sampleCheckSources?.[pk];
      const shared = key && cache.checks?.[key];
      if (prior && (prior.key !== key || !shared || stable({ ...prior, key: undefined, mode: undefined }) !== stable(shared))) {
        if (fr.passages[pk] === 'fine') delete fr.passages[pk];
        delete fr.sampleCheckSources[pk];
        changed = true;
      }
      // An explicit concern, unsure, or cleared check wins over shared evidence.
      if (!fr.passages[pk] && !fr.sampleCheckOverrides?.[pk] && shared && shared.checked_by === reviewer(context)) {
        fr.passages[pk] = 'fine';
        (fr.sampleCheckSources ||= {})[pk] = { key, mode: 'reused', ...shared };
        changed = true;
      }
    }
  }
  return changed;
}

export function passageCheckSources(findingReview) {
  return Object.fromEntries(Object.entries(findingReview.sampleCheckSources || {})
    .filter(([pk]) => findingReview.passages?.[pk] === 'fine')
    .map(([pk, { key: _key, ...source }]) => [pk, { kind: 'shared_sample_check', ...source }]));
}
