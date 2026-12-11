// Inbound saved-alert mail (docs/MONTHLY_SEARCHES.md, "Alert emails").
//
// Email Routing hands this Worker every message sent to the private alert address. The
// Worker only files the raw message in the private bucket; scripts/monthly_alerts.py reads
// it later. Nothing is parsed for content, answered or published here.
//
//   monthly-alerts/inbox/<id>.eml + .json       an authenticated database vendor or allow-listed forwarder
//   monthly-alerts/quarantine/<id>.eml + .json  anyone else: kept for a person, never bounced
//   monthly-alerts/seen/<id>.json               the claim that makes redelivery a no-op
//
// A sender is trusted only when the receiving mail server says the message is authentic:
// its Authentication-Results header (the topmost one, written by a server named in
// AUTH_SERVERS) must show a pass aligned with the sender's domain. A From header that names
// a vendor proves nothing by itself.
//
// The alert address is the secret ALERT_RCPT (wrangler secret put ALERT_RCPT). It is never
// written to the repository, to logs or to the stored envelope.

export const MAX_BYTES = 10 * 1024 * 1024;
export const VENDOR_DOMAINS = ['clarivate.com', 'webofscience.com', 'elsevier.com', 'scopus.com', 'embase.com',
  'ebsco.com', 'ebscohost.com', 'epnet.com', 'wiley.com', 'cochrane.org'];
export const FORWARDERS = ['m.massontrottier@uq.edu.au'];
// Mail servers whose Authentication-Results are believed: Cloudflare Email Routing.
export const AUTH_SERVERS = ['mx.cloudflare.net'];
const PREFIX = 'monthly-alerts/';
const FAILED = ['fail', 'softfail', 'permerror'];
const ADDR = /^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$/i;

const lower = (s) => String(s ?? '').trim().toLowerCase();
const within = (domain, parent) => domain === parent || domain.endsWith('.' + parent);
const list = (s) => String(s || '').split(',').map(lower).filter(Boolean);

// Header fields of the raw message, in order: [[lower-case name, unfolded value], ...]. Read
// from the bytes that were received, so "topmost" and "exactly one" mean what they say.
export function rawHeaders(raw) {
  const limit = Math.min(raw.byteLength, 512 * 1024);
  let end = limit;
  for (let i = 0; i + 1 < limit; i++) {
    if (raw[i] === 10 && (raw[i + 1] === 10 || (raw[i + 1] === 13 && raw[i + 2] === 10))) { end = i; break; }
  }
  const fields = [];
  for (const line of new TextDecoder().decode(raw.subarray(0, end)).split(/\r?\n/)) {
    if (/^[ \t]/.test(line)) { if (fields.length) fields[fields.length - 1][1] += ' ' + line.trim(); continue; }
    const colon = line.indexOf(':');
    if (colon > 0) fields.push([line.slice(0, colon).trim().toLowerCase(), line.slice(colon + 1).trim()]);
  }
  return fields;
}

// The one mailbox of a From header: `Name <a@b>` or a bare `a@b`. Anything else is '' —
// several addresses, a group, an address in the display name next to another one, stray
// brackets or quotes. A header that can be read two ways is not read at all.
export function mailbox(header) {
  let text = String(header ?? '');
  if (/[\r\n\0]/.test(text)) return '';
  text = text.replace(/"(?:[^"\\]|\\.)*"/g, ' ');                       // quoted display names
  for (let before; before !== text;) { before = text; text = text.replace(/\([^()]*\)/g, ' '); }   // comments
  if (/[",;:()\\]/.test(text)) return '';                               // lists, groups, unbalanced quotes or comments
  const angled = [...text.matchAll(/<([^<>]*)>/g)];
  let spec;
  if (angled.length === 1) {
    const [whole] = angled[0], at = angled[0].index;
    if (/[<>@]/.test(text.slice(0, at)) || text.slice(at + whole.length).trim()) return '';
    spec = angled[0][1].trim();
  } else if (!angled.length && !/[<>]/.test(text)) spec = text.trim();
  else return '';
  return ADDR.test(spec) ? spec.toLowerCase() : '';
}

export const domainOf = (addr) => lower(addr).split('@').pop() || '';

// Relaxed alignment: the same domain, or one inside the other (alerts@email.scopus.com is
// signed by scopus.com). A bare top-level name never aligns with anything.
const aligned = (a, b) => !!a && !!b && (a === b || (b.includes('.') && a.endsWith('.' + b)) || (a.includes('.') && b.endsWith('.' + a)));

// One Authentication-Results value: { server, results: [{ method, result, props }] }.
export function authResults(value) {
  let text = String(value ?? '');
  for (let before; before !== text;) { before = text; text = text.replace(/\([^()]*\)/g, ' '); }
  const [head, ...parts] = text.split(';');
  const server = lower(head).split(/\s+/)[0];
  if (!server) return null;
  const results = [];
  for (const part of parts) {
    const found = part.match(/^\s*([a-z0-9-]+)\s*=\s*([a-z]+)/i);
    if (!found) continue;
    const props = {};
    for (const [, name, quoted, plain] of part.matchAll(/([a-z0-9-]+\.[a-z0-9_-]+)\s*=\s*(?:"([^"]*)"|([^\s;"]+))/gi)) props[name.toLowerCase()] = lower(quoted ?? plain);
    results.push({ method: found[1].toLowerCase(), result: found[2].toLowerCase(), props });
  }
  return { server, results };
}

// What the receiving server established about `domain`:
//   pass       DMARC passed for it, or DKIM / SPF passed with an aligned domain
//   fail       an explicit failure (fail, softfail, permerror), or DMARC did not pass
//   none       nothing aligned passed: unauthenticated or ambiguous
//   missing    no Authentication-Results header at all
//   untrusted  the topmost header was not written by a server in AUTH_SERVERS (it can be forged)
export function authentication(header, domain, env = {}) {
  if (!String(header ?? '').trim()) return 'missing';
  const parsed = authResults(header);
  if (!parsed || ![...AUTH_SERVERS, ...list(env.AUTH_SERVERS)].includes(parsed.server)) return 'untrusted';
  const of = (method) => parsed.results.filter((r) => r.method === method);
  if (of('dmarc').some((r) => FAILED.includes(r.result))) return 'fail';
  const pass = (method, ...names) => of(method).some((r) => r.result === 'pass' && names.some((n) => aligned(domainOf(r.props[n]), domain)));
  if (pass('dmarc', 'header.from') || pass('dkim', 'header.d', 'header.i') || pass('spf', 'smtp.mailfrom')) return 'pass';
  return parsed.results.some((r) => ['dmarc', 'dkim', 'spf'].includes(r.method) && FAILED.includes(r.result)) ? 'fail' : 'none';
}

// vendor: the single visible sender is a database vendor and the message is authenticated
// for that domain. forward: the envelope sender is one named person and the message is
// authenticated for that person's domain. Anything else is quarantined, with the reason.
export function assess(envelopeFrom, fromHeaders, authHeader, env = {}) {
  const sender = fromHeaders.length === 1 ? mailbox(fromHeaders[0]) : '';
  if (!sender) return { trust: 'quarantine', reason: 'from-header' };
  const domain = domainOf(sender), envelope = lower(envelopeFrom);
  const vendor = VENDOR_DOMAINS.some((d) => within(domain, d));
  const forwarder = [...FORWARDERS, ...list(env.FORWARD_ALLOWLIST)].includes(envelope);
  if (!vendor && !forwarder) return { trust: 'quarantine', reason: 'sender' };
  let auth = vendor ? authentication(authHeader, domain, env) : '';
  if (auth === 'pass') return { trust: 'vendor', auth };
  if (forwarder && auth !== 'fail') {
    auth = authentication(authHeader, domainOf(envelope), env);
    if (auth === 'pass') return { trust: 'forward', auth };
  }
  return { trust: 'quarantine', reason: `auth-${auth}`, auth };
}

export const classify = (envelopeFrom, headerFrom, env = {}, authHeader = '') => assess(envelopeFrom, [headerFrom], authHeader, env).trust;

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
  const fields = rawHeaders(raw);
  const all = (name) => fields.filter(([n]) => n === name).map(([, value]) => value);
  const first = (name) => all(name)[0] || '';
  // Trust is settled before anything is stored or forwarded.
  const { trust, auth = '', reason = '' } = assess(message.from, all('from'), first('authentication-results'), env);
  const received = now.toISOString();

  // Claim the message. The conditional write succeeds for exactly one delivery of the same
  // bytes, so two concurrent deliveries cannot both store or both forward.
  const seen = `${PREFIX}seen/${id}.json`;
  const claim = await env.REPORTS.put(seen, JSON.stringify({ id, trust, received_at: received }),
    { onlyIf: { etagDoesNotMatch: '*' }, httpMetadata: { contentType: 'application/json' } });
  if (claim === null) return { stored: false, reason: 'duplicate', id };

  const prefix = PREFIX + (trust === 'quarantine' ? 'quarantine/' : 'inbox/');
  const envelope = {
    id, raw_sha256: sha, message_id: first('message-id'), envelope_from: lower(message.from),
    header_from: all('from').join(', '), subject: first('subject'), received_at: received,
    trust, auth, ...(reason ? { quarantine_reason: reason } : {}), size: raw.byteLength, auth_results: first('authentication-results'),
  };
  try {
    // Raw message first: an envelope never exists without the mail it describes.
    await env.REPORTS.put(`${prefix}${id}.eml`, raw, { httpMetadata: { contentType: 'message/rfc822' } });
    await env.REPORTS.put(`${prefix}${id}.json`, JSON.stringify(envelope), { httpMetadata: { contentType: 'application/json' } });
  } catch (error) {
    // Not stored: give the claim back so the sender's retry is accepted, then fail loudly.
    try { await env.REPORTS.delete(seen); } catch { /* the retry is then treated as a duplicate; the error below still surfaces */ }
    throw error;
  }

  // An authenticated vendor alert that arrived directly also goes to the researcher's inbox.
  // Mail that came through UQ, or that this Worker already forwarded, is never sent back: no
  // loops. Quarantined mail (spoofed, unauthenticated, ambiguous) is never forwarded.
  let forwarded = false;
  const fromUq = within(domainOf(message.from), 'uq.edu.au');
  if (trust === 'vendor' && !fromUq && !first('x-strokekb-alert') && env.FORWARD_VENDOR_COPY !== 'false' && env.MONTHLY_TO) {
    try {
      await message.forward(env.MONTHLY_TO, new Headers({ 'X-StrokeKB-Alert': id }));
      forwarded = true;
    } catch { /* the stored copy is what matters; a failed courtesy copy must not bounce the alert */ }
  }
  return { stored: true, id, trust, forwarded };
}
