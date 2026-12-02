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
  if (!reviewer(context) || !context.digest || !draft.citation || !passage?.supports
      || !text(passage.quote) || !(Number(passage.page) > 0)
      || Object.keys(review?.edits || {}).length || review?.added?.length) return null;
  if (passage.supports === 'sample' && (!finding.sample || !Object.values(finding.sample).some(v => v !== null && v !== '' && v !== undefined))) return null;
  const pdf = /^[a-f0-9]{16,64}$/i.test(context.pdfFingerprint || '') ? context.pdfFingerprint.toLowerCase() : null;
  return stable({ version: 1, reviewer: reviewer(context), citation: draft.citation,
    // Without a known PDF version, sharing is restricted to this exact draft.
    source: pdf || { path: draft.path, digest: context.digest },
    passage: { page: Number(passage.page), section: text(passage.section), quote: text(passage.quote), supports: passage.supports },
    scope: { ...(passage.supports === 'sample' ? {} : { field: finding[passage.supports] ?? null, claim: finding.claim ?? null, target: finding.target ?? null, method: finding.method ?? null }), sample: finding.sample, population: finding.population ?? null, cohort: finding.cohort ?? null,
      subgroup: finding.subgroup ?? null, analysis_sample: finding.analysis_sample ?? null,
      outcome_timing: finding.outcome_timing ?? null, validation: finding.validation ?? null,
      n_analysed: finding.lesion_mapping?.n_analysed ?? null,
      statistics_n: finding.statistics?.n ?? null, statistics_n_analysed: finding.statistics?.n_analysed ?? null } });
}

const concernKey = (draft, context, finding, index) => stable([draft.path, context.digest, finding.id, String(index)]);
function forgetCheck(cache, key) {
  delete cache.checks[key];
  const alias = cache.aliases?.[key];
  if (alias) { delete cache.checks[alias]; delete cache.aliases[alias]; delete cache.aliases[key]; }
}

function passageIdentity(draft, passage, context) {
  if (!reviewer(context) || !context.digest || !draft.citation || !text(passage?.quote) || !(Number(passage.page)>0)) return null;
  const pdf = /^[a-f0-9]{16,64}$/i.test(context.pdfFingerprint || '') ? context.pdfFingerprint.toLowerCase() : null;
  return stable({ reviewer:reviewer(context), citation:draft.citation, source:pdf || {path:draft.path,digest:context.digest}, passage:{page:Number(passage.page),quote:text(passage.quote)} });
}
function identityFromKey(key) {
  try { const x=JSON.parse(key); return stable({reviewer:x.reviewer,citation:x.citation,source:x.source,passage:{page:x.passage.page,quote:x.passage.quote}}); } catch { return null; }
}

export function setPassageCheck(draft, finding, index, review, cache, context, value, now = new Date().toISOString()) {
  const fr = review.findings[finding.id] ||= freshFinding();
  fr.passages ||= {};
  const pk = String(index);
  const old = fr.sampleCheckSources?.[pk];
  const identity = passageIdentity(draft, finding.source_passages?.[index], context);
  const key = sampleCheckKey(draft, finding, finding.source_passages?.[index], fr, context) || identity;
  cache.checks ||= {};
  // Text/page verification belongs to the passage, not model-written population summaries.
  for (const cached of Object.keys(cache.checks)) if (identity && identityFromKey(cached) === identity) {
    forgetCheck(cache,cached); if(value !== 'fine') (cache.restored ||= {})[cached]=now;
  }
  if (old && (!key || old.key !== key || value !== 'fine')) forgetCheck(cache, old.key);
  if (value !== 'fine' && key) { forgetCheck(cache, key); (cache.restored ||= {})[key] = now; }
  if (fr.sampleCheckSources) delete fr.sampleCheckSources[pk];
  (fr.sampleCheckOverrides ||= {})[pk] = value !== 'fine';
  if (value) fr.passages[pk] = value;
  else delete fr.passages[pk];
  if (value === 'fine' && key) {
    const entry = { checked_by: reviewer(context), checked_at: now,
      source: { draft: draft.path, finding: finding.id, passage: pk, draft_digest: context.digest },
      pdf_fingerprint: context.pdfFingerprint || null,
      ...(fr.passageEdits?.[pk] ? { correction: { ...fr.passageEdits[pk] } } : {}) };
    forgetCheck(cache, key);
    cache.checks[key] = entry;
    if (entry.correction) {
      const alias = sampleCheckKey(draft, finding, { ...finding.source_passages[index], ...entry.correction }, fr, context);
      if (alias && alias !== key) {
        const { correction, ...checkedOriginal } = entry;
        cache.checks[alias] = checkedOriginal;
        (cache.aliases ||= {})[key] = alias; cache.aliases[alias] = key;
      }
    }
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
      const concern = cache.concerns?.[concernKey(draft,context,finding,index)];
      if (concern && fr.sampleCheckSources?.[pk]?.mode !== 'direct' && (!fr.passages[pk] || fr.passages[pk] === 'fine')) {
        fr.passages[pk] = concern; (fr.sampleCheckOverrides ||= {})[pk] = true;
        if(fr.sampleCheckSources) delete fr.sampleCheckSources[pk]; changed = true;
      }
      const scopedKey = sampleCheckKey(draft, finding, passage, fr, context);
      const identity = passageIdentity(draft,passage,context);
      const key = scopedKey || identity;
      const prior = fr.sampleCheckSources?.[pk];
      const exact = scopedKey && cache.checks?.[scopedKey];
      const candidate = exact || (identity && Object.entries(cache.checks || {}).find(([k]) => identityFromKey(k) === identity)?.[1]);
      // Never replace a conflicting local correction or explicit concern.
      const local = fr.passageEdits?.[pk];
      const shared = candidate && (!local || stable(local) === stable(candidate.correction) || prior?.correction && stable(local) === stable(prior.correction)) ? candidate : null;
      if (prior && (prior.key !== key || !shared || stable({ ...prior, key: undefined, mode: undefined }) !== stable(shared))) {
        if (fr.passages[pk] === 'fine') delete fr.passages[pk];
        delete fr.sampleCheckSources[pk];
        changed = true;
      }
      // An explicit concern, unsure, or cleared check wins over shared evidence.
      if (!fr.passages[pk] && !fr.sampleCheckOverrides?.[pk] && shared && shared.checked_by === reviewer(context)) {
        if (shared.correction) (fr.passageEdits ||= {})[pk] = { ...shared.correction };
        else if (prior?.correction && stable(local) === stable(prior.correction)) delete fr.passageEdits[pk];
        fr.passages[pk] = 'fine';
        (fr.sampleCheckSources ||= {})[pk] = { key, mode: exact ? 'reused' : 'source_only', ...shared };
        changed = true;
      }
    }
  }
  return changed;
}

export function passageCheckSources(findingReview) {
  return Object.fromEntries(Object.entries(findingReview.sampleCheckSources || {})
    .filter(([pk]) => findingReview.passages?.[pk] === 'fine')
    .map(([pk, { key: _key, ...source }]) => [pk, { kind: source.mode === 'source_only' ? 'shared_source_passage_check' : 'shared_sample_check', ...source }]));
}

/** Restore this reviewer's exact-version submitted checks, including same-send corrections. */
export function restorePassageChecks(drafts, bindings, records, cache, contextFor) {
  for (const record of records.filter(r => r.kind === 'verdict').sort((a,b) => String(a.submitted).localeCompare(String(b.submitted)))) {
    const d = drafts.find(d => d.path === record.id), bound = bindings[record.id];
    if (!d || !bound?.digest || bound.digest !== record.draft_digest) continue;
    const context = contextFor(d);
    if (record.reviewer !== context.reviewer) continue;
    const review = { findings: {} };
    for (const f of d.findings) {
      const submitted = record.per_finding?.find(x => x.id === f.id);
      if (!submitted) continue;
      const fr = review.findings[f.id] = freshFinding();
      const edits = records.filter(x => x.kind === 'edit' && x.id === d.path && x.finding === f.id && x.reviewer === record.reviewer && x.submitted === record.submitted);
      for (const edit of edits) for (const p of edit.passages_edited || []) {
        const original = f.source_passages?.[p.index];
        if (original && stable(original) === stable(p.old) && text(p.new?.quote) && Number(p.new.page) > 0)
          (fr.passageEdits ||= {})[String(p.index)] = { quote:p.new.quote, page:p.new.page };
      }
      for (const index of new Set([...Object.keys(submitted.passages || {}), ...Object.keys(fr.passageEdits || {})])) {
        const value = submitted.passages?.[index];
        const ck = concernKey(d,context,f,index);
        if(value && value !== 'fine') (cache.concerns ||= {})[ck] = value;
        else if(cache.concerns) delete cache.concerns[ck];
        if ((value && value !== 'fine') || (!value && !fr.passageEdits?.[index]) || !f.source_passages?.[Number(index)]) continue;
        const key = sampleCheckKey(d,f,f.source_passages[Number(index)],fr,context);
        // A newer browser decision or revocation must not be overwritten by old receipts.
        if (!key || cache.checks?.[key]?.checked_at >= record.submitted || cache.restored?.[key] >= record.submitted) continue;
        setPassageCheck(d,f,Number(index),review,cache,context,'fine',record.submitted);
        (cache.restored ||= {})[key] = record.submitted;
      }
    }
  }
}
