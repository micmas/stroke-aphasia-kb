export const hasFindingEdits = fr => Boolean(Object.keys(fr.edits || {}).length || fr.added?.length || Object.keys(fr.passageEdits || {}).length);

export function correctedPassage(finding, index, fr) {
  return { ...finding.source_passages[index], ...(fr.passageEdits?.[String(index)] || {}) };
}

export function savePassageCorrection(finding, index, fr, quote, page) {
  if (!quote.trim()) throw new Error('The quoted passage cannot be empty.');
  if (!Number.isSafeInteger(page) || page < 1) throw new Error('Enter a positive whole PDF page number.');
  const original = finding.source_passages[index];
  fr.passageEdits ||= {};
  if (quote === original.quote && page === original.page) delete fr.passageEdits[String(index)];
  else fr.passageEdits[String(index)] = { quote, page };
  (fr.passages ||= {})[String(index)] = 'fine';
  if (fr.sampleCheckSources) delete fr.sampleCheckSources[String(index)];
  (fr.sampleCheckOverrides ||= {})[String(index)] = false;
}

export function passageEditsPayload(finding, fr) {
  return Object.keys(fr.passageEdits || {}).map(key => ({ index: Number(key),
    old: finding.source_passages[Number(key)], new: correctedPassage(finding, Number(key), fr) }));
}
