// Monthly search summary, plus at most one short update a day (docs/MONTHLY_SEARCHES.md).
//
// The receipt monthly/email/<month>.json lists the delivery runs an email has already
// covered. The first email of a month is the summary; later runs are reported only when
// they add papers, deliver a partial alert, or fail.
const REPORT = 'https://raw.githubusercontent.com/micmas/stroke-aphasia-kb/main/explorer/monthly-search.json';
const CHAPTERS = ['aphasia', 'dysphagia', 'practice'];
const EBSCO_EXPIRY = '2027-12-10';   // EBSCOhost saved alerts and their feeds stop on this date unless renewed
const LINKS = ['Coverage: https://stroke-kb.app/aphasia/#/coverage', 'Aphasia screening: https://review.aphasia-kb.app/#/screen/ta',
  'Dysphagia screening: https://review.dysphagia-kb.app/#/screen/ta', 'Practice screening: https://review.stroke-kb.app/'];

// Brisbane calendar month and day, from numeric parts so locale punctuation cannot matter.
export function brisbane(now) {
  const parts = Object.fromEntries(new Intl.DateTimeFormat('en', { timeZone: 'Australia/Brisbane', year: 'numeric', month: '2-digit', day: '2-digit' })
    .formatToParts(now).map((p) => [p.type, p.value]));
  return { month: `${parts.year}-${parts.month}`, day: `${parts.year}-${parts.month}-${parts.day}` };
}

export function expiryNote(history, now = new Date()) {
  const dates = (history.alerts || []).filter((a) => a.status === 'active' && a.expires).map((a) => a.expires).sort();
  const date = dates[0] || EBSCO_EXPIRY;
  const days = Math.ceil((Date.parse(`${date}T00:00:00+10:00`) - now.getTime()) / 86400000);
  if (days < 0) return `WARNING: the EBSCOhost saved alerts expired on ${date}. Renew them in EBSCOhost; until then CINAHL, PsycINFO and MEDLINE (EBSCO) updates do not arrive.`;
  if (days <= 45) return `WARNING: the EBSCOhost saved alerts expire on ${date} (${days} days). Renew them in EBSCOhost so CINAHL, PsycINFO and MEDLINE (EBSCO) updates continue.`;
  return `EBSCOhost saved alerts and feeds expire on ${date}; renew them in EBSCOhost before then.`;
}

const noteworthy = (run) => run.added > 0 || run.failed_searches > 0 || (run.alerts?.truncated?.length || 0) > 0
  || (run.alerts?.failed || 0) > 0 || (run.alerts?.quarantined || 0) > 0;

export function monthlyMessage(history, { runs, update = false, now = new Date() } = {}) {
  const latest = history.runs?.[0]; if (!latest) throw Error('No delivered monthly report');
  runs = runs || history.runs.filter((r) => r.month === latest.month);
  const newest = runs[0] || latest;
  const sum = (pick) => runs.reduce((n, r) => n + (pick(r) || 0), 0);
  const chapterLines = CHAPTERS.map((ch) => {
    const added = sum((r) => r.chapters?.[ch]?.added);
    const pdfs = runs.map((r) => r.chapters?.[ch]?.pdf).filter(Boolean);
    const count = (k) => pdfs.reduce((n, p) => n + (p[k] || 0), 0);
    const pdf = pdfs.length ? ` Open-access PDFs: ${count('available')} saved of ${count('attempted')} checked${count('retry') ? `, ${count('retry')} to retry` : ''}.` : '';
    return { added, line: `${ch}: ${added} new papers.${pdf}` };
  });
  const partial = [...new Set(runs.flatMap((r) => r.alerts?.truncated || []))];
  const failed = sum((r) => r.failed_searches), feeds = sum((r) => r.alerts?.failed), held = sum((r) => r.alerts?.quarantined);
  const problems = [
    ...(partial.length ? [`Partial alerts - the email listed only some records, so a full export is needed: ${partial.join('; ')}.`] : []),
    ...(failed ? [`${failed} searches failed; their previous state is retained and they are retried next run.`] : []),
    ...(feeds ? [`${feeds} alert feeds could not be read.`] : []),
    ...(held ? [`${held} alert messages were set aside for checking (unrecognised sender or alert).`] : []),
  ];
  const { day } = brisbane(now);
  const total = chapterLines.reduce((n, c) => n + c.added, 0);
  return {
    month: latest.month, update,
    subject: update ? `Stroke KB search update - ${day}` : `Stroke KB monthly search summary - ${latest.month}`,
    body: [update ? `Literature update — ${day} (since the ${latest.month} monthly summary)` : `Monthly literature update — ${latest.month}`, '',
      `${total} new papers added to screening.`, ...chapterLines.map((c) => c.line), '',
      ...(problems.length ? [...problems, ''] : []),
      `Last delivery: ${newest.date}.${problems.length ? '' : ' No searches failed.'}`, newest.scope || '',
      'New papers appear first in title/abstract screening. Local models provide suggestions when your Mac and Ollama are available; human screening remains required.',
      ...(update ? [] : ['', expiryNote(history, now)]), '',
      ...LINKS, `Run details: https://github.com/micmas/stroke-aphasia-kb/actions/runs/${newest.run_id}`].join('\n'),
  };
}

export async function sendMonthly(env, send, fetcher = fetch, now = new Date()) {
  // A failed or missing delivery never masquerades as zero.
  const response = await fetcher(REPORT, { headers: { 'Cache-Control': 'no-cache' } });
  if (!response.ok) throw Error('Monthly delivery report unavailable');
  const history = await response.json();
  if (!history.runs?.length) throw Error('No delivered monthly report');
  const { month, day } = brisbane(now);
  const runs = history.runs.filter((r) => r.month === month);
  if (!runs.length) return { sent: false, reason: 'No delivery this month' };
  const key = `monthly/email/${month}.json`;
  const stored = await env.REPORTS.get(key);
  const receipt = stored ? await stored.json() : null;
  if (!receipt) {
    await send(monthlyMessage(history, { runs, now }));
    // The receipt is written only after sending succeeded, so a failure is retried tomorrow.
    await env.REPORTS.put(key, JSON.stringify({ sent_at: now.toISOString(), to: env.MONTHLY_TO, month, covered_run_ids: runs.map((r) => r.run_id), updates: [] }));
    return { sent: true, kind: 'monthly' };
  }
  // Receipts written before run tracking cover every run delivered up to their send time.
  const covered = new Set(receipt.covered_run_ids || runs.filter((r) => Date.parse(r.date) <= Date.parse(receipt.sent_at)).map((r) => r.run_id));
  const fresh = runs.filter((r) => !covered.has(r.run_id));
  const notable = fresh.filter(noteworthy);
  if (!notable.length) return { sent: false, reason: 'Already sent' };
  if (receipt.last_update_day === day) return { sent: false, reason: 'Daily update already sent' };
  await send(monthlyMessage(history, { runs: notable, update: true, now }));
  await env.REPORTS.put(key, JSON.stringify({ ...receipt, covered_run_ids: [...covered, ...fresh.map((r) => r.run_id)], last_update_day: day,
    updates: [...(receipt.updates || []), { sent_at: now.toISOString(), run_ids: notable.map((r) => r.run_id) }] }));
  return { sent: true, kind: 'update' };
}
