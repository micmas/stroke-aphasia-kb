// Inbound saved-alert mail (docs/MONTHLY_SEARCHES.md, "Alert emails").
//
// Email Routing hands this Worker every message sent to the private alert address. The
// Worker only files the raw message in the private bucket; scripts/monthly_alerts.py reads
// it later. Nothing is parsed, answered or published here.
//
//   monthly-alerts/inbox/<id>.eml + .json       a database vendor, or an allow-listed forwarder
//   monthly-alerts/quarantine/<id>.eml + .json  anyone else: kept for a person, never bounced
//   monthly-alerts/seen/<id>.json               marker that makes redelivery a no-op
//
// The alert address is the secret ALERT_RCPT (wrangler secret put ALERT_RCPT). It is never
// written to the repository, to logs or to the stored envelope.

export const MAX_BYTES = 10 * 1024 * 1024;
export const VENDOR_DOMAINS = ['clarivate.com', 'webofscience.com', 'elsevier.com', 'scopus.com', 'embase.com',
  'ebsco.com', 'ebscohost.com', 'epnet.com', 'wiley.com', 'cochrane.org'];
export const FORWARDERS = ['m.massontrottier@uq.edu.au'];
const PREFIX = 'monthly-alerts/';

const lower = (s) => String(s ?? '').trim().toLowerCase();
const within = (domain, parent) => domain === parent || domain.endsWith('.' + parent);

// The address inside a From header: `Name <a@b>` or a bare `a@b`.
export function address(header) {
  const text = String(header ?? '');
  const bracketed = [...text.matchAll(/<([^<>\s]+@[^<>\s]+)>/g)].pop();
  const bare = text.match(/[^\s<>"',;:()]+@[^\s<>"',;:()]+/);
  return lower(bracketed ? bracketed[1] : bare ? bare[0] : '');
}

export const domainOf = (addr) => lower(addr).split('@').pop() || '';

// vendor: the visible sender is a database vendor. forward: the envelope sender is one
// named person. Anything else is quarantined.
export function classify(envelopeFrom, headerFrom, env = {}) {
  const domain = domainOf(address(headerFrom));
  if (domain && VENDOR_DOMAINS.some((d) => within(domain, d))) return 'vendor';
  const allowed = [...FORWARDERS, ...String(env.FORWARD_ALLOWLIST || '').split(',')].map(lower).filter(Boolean);
  return allowed.includes(lower(envelopeFrom)) ? 'forward' : 'quarantine';
}

const hex = (buffer) => [...new Uint8Array(buffer)].map((b) => b.toString(16).padStart(2, '0')).join('');

export async function handleEmail(message, env, ctx, now = new Date()) {
  const expected = lower(env.ALERT_RCPT);
  if (!expected) { message.setReject('Address not configured'); return { stored: false, reason: 'unconfigured' }; }
  if (lower(message.to) !== expected) { message.setReject('Unknown recipient'); return { stored: false, reason: 'recipient' }; }
  if (Number(message.rawSize) > MAX_BYTES) { message.setReject('Message too large'); return { stored: false, reason: 'size' }; }
  const raw = new Uint8Array(await new Response(message.raw).arrayBuffer());
  if (raw.byteLength > MAX_BYTES) { message.setReject('Message too large'); return { stored: false, reason: 'size' }; }

  const sha = hex(await crypto.subtle.digest('SHA-256', raw));
  const id = sha.slice(0, 32);
  for (const folder of ['seen/', 'inbox/', 'quarantine/']) {
    if (await env.REPORTS.head(`${PREFIX}${folder}${id}.json`)) return { stored: false, reason: 'duplicate', id };
  }

  const headers = message.headers;
  const trust = classify(message.from, headers.get('from'), env);
  const prefix = PREFIX + (trust === 'quarantine' ? 'quarantine/' : 'inbox/');
  const envelope = {
    id, raw_sha256: sha, message_id: headers.get('message-id') || '', envelope_from: lower(message.from),
    header_from: headers.get('from') || '', subject: headers.get('subject') || '', received_at: now.toISOString(),
    trust, size: raw.byteLength, auth_results: headers.get('authentication-results') || '',
  };
  // Raw message first: an envelope never exists without the mail it describes.
  await env.REPORTS.put(`${prefix}${id}.eml`, raw, { httpMetadata: { contentType: 'message/rfc822' } });
  await env.REPORTS.put(`${prefix}${id}.json`, JSON.stringify(envelope), { httpMetadata: { contentType: 'application/json' } });
  await env.REPORTS.put(`${PREFIX}seen/${id}.json`, JSON.stringify({ id, trust, received_at: envelope.received_at }));

  // A vendor alert that arrived directly also goes to the researcher's inbox. Mail that
  // came through UQ, or that this Worker already forwarded, is never sent back: no loops.
  let forwarded = false;
  const fromUq = within(domainOf(message.from), 'uq.edu.au');
  if (trust === 'vendor' && !fromUq && !headers.get('x-strokekb-alert') && env.FORWARD_VENDOR_COPY !== 'false' && env.MONTHLY_TO) {
    try {
      await message.forward(env.MONTHLY_TO, new Headers({ 'X-StrokeKB-Alert': id }));
      forwarded = true;
    } catch { /* the stored copy is what matters; a failed courtesy copy must not bounce the alert */ }
  }
  return { stored: true, id, trust, forwarded };
}
