#!/usr/bin/env python3
"""Saved-alert ingestion for monthly reference discovery.

Reads alert emails captured by the inbound mail Worker, private EBSCOhost RSS feeds
and manually uploaded RIS/NBIB/CSV exports, and stages their records for
`monthly_delivery.py`. Nothing here makes a screening decision.

    collect  read the private inbox and feeds; write staged records and a report
    archive  after delivery was pushed: file the processed messages, update the ledger
    import   upload a complete export for one saved alert (picked up by the next collect)
    release  move a quarantined message back to the inbox after a person checked it
    status   read-only counts and message metadata for the inbox, quarantine, archive and feeds
    coverage audit which core databases each chapter is searched in (--strict, --publish)

Raw messages, feed addresses and licensed abstracts stay in the private bucket. An
alert that cannot be tied to exactly one active entry of screening/monthly-alerts.json
is quarantined, never guessed.
"""
import argparse
import csv
import datetime as dt
import email
import email.policy
import email.utils
import hashlib
import html
import io
import json
import os
import re
import sys
import time
import unicodedata
import urllib.parse as U
import urllib.request as H
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

import screening as S
from build_dysphagia_staging import convert, norm, records as tagged_records

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = 'screening/monthly-alerts.json'
BUCKET = 'stroke-aphasia-kb-pdfs'
PREFIX = 'monthly-alerts/'
INBOX, QUARANTINE, ARCHIVE = PREFIX + 'inbox/', PREFIX + 'quarantine/', PREFIX + 'archive/'
LEDGER, FEEDS = PREFIX + 'ledger.json', PREFIX + 'feeds.json'
USER_AGENT = 'Stroke-KB-monthly-alerts/1.0 (+https://stroke-kb.app)'
FEED_HOSTS = ('ebsco.com', 'ebscohost.com', 'epnet.com')
PLATFORM_DOMAINS = {'clarivate.com': 'web_of_science', 'webofscience.com': 'web_of_science', 'scopus.com': 'scopus',
                    'embase.com': 'embase', 'ebsco.com': 'ebscohost', 'ebscohost.com': 'ebscohost', 'epnet.com': 'ebscohost'}
PARTICLES = {'van', 'von', 'der', 'den', 'de', 'del', 'della', 'di', 'da', 'dos', 'du', 'la', 'le', 'ten', 'ter', 'st', 'st.', 'al', 'el', 'bin', 'ibn'}


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')


# ----------------------------------------------------------------------------
# Shared identity normalisers (also used by monthly_delivery.matches)
# ----------------------------------------------------------------------------

def _name_parts(name):
    """(family tokens, whether the family name was unambiguous) for one author string."""
    name = ' '.join(str(name or '').replace(' ', ' ').split())
    if not name:
        return [], False
    if ',' in name:                                   # "Smith, John" / "van der Berg, A."
        return name.split(',')[0].split(), True
    tokens = name.split()
    kept = list(tokens)
    while len(kept) > 1 and re.fullmatch(r'(?:[A-Z]\.?-?){1,4}', kept[-1]):
        kept.pop()                                    # "Smith JA" / "Smith J.-P."
    if len(kept) < len(tokens) or len(kept) == 1:
        return kept, True
    # "John Smith" / "Anna van der Berg": the family name is the last word plus its particles.
    family = [kept[-1]]
    for token in reversed(kept[:-1]):
        if token.lower() not in PARTICLES:
            break
        family.insert(0, token)
    return family, False


def family_name(name):
    """Family name of one author as written: 'Smith J', 'Smith, John' and 'John Smith' give 'Smith'."""
    return ' '.join(_name_parts(name)[0])


def surname(name):
    """Normalised family name: the comparison key for family_name."""
    return norm(family_name(name))


def as_authors(value):
    """Authors as a list of strings, whatever shape a register stored them in."""
    if isinstance(value, (list, tuple)):
        return [str(a).strip() for a in value if str(a or '').strip()]
    text = str(value or '').strip()
    if not text:
        return []
    return [a.strip() for a in (text.split(';') if ';' in text else re.split(r',\s+(?=[^,]+\s)', text)) if a.strip()]


INITIALS = re.compile(r'(?:[A-Z]\.?-?){1,4}')


def _readings(name):
    """(family words, given words, usual reading?) for one author string.

    'Smith J' and 'Smith, John' have one reading. 'John Smith' is read as Smith; the
    reverse reading (family John) is kept only as unusual, for 'Zhang Wei' / 'Wei Zhang'."""
    name = ' '.join(str(name or '').split())
    if not name:
        return []
    if ',' in name:
        family, _, given = name.partition(',')
        return [(family.split(), given.split(), True)]
    tokens = name.split()
    kept = list(tokens)
    while len(kept) > 1 and INITIALS.fullmatch(kept[-1]):
        kept.pop()
    if len(kept) < len(tokens) or len(kept) == 1:
        return [(kept, tokens[len(kept):], True)]
    family = [kept[-1]]
    for token in reversed(kept[:-1]):
        if token.lower() not in PARTICLES:
            break
        family.insert(0, token)
    return [(family, kept[:len(kept) - len(family)], True), (kept[:1], kept[1:], False)]


def _author_readings(record):
    """Readings of a record's first author. Registers disagree about the form: screen.py keeps
    the first word ('van' of 'van der Berg A'), exports keep 'Surname, Given', OpenAlex keeps
    'Given Surname'."""
    readings = []
    first = str(record.get('first_author') or '').split(',')[0].split()
    while len(first) > 1 and INITIALS.fullmatch(first[-1]):
        first.pop()
    if first:
        readings.append((first, [], True))            # a family name by definition
    authors = as_authors(record.get('authors'))
    return readings + (_readings(authors[0]) if authors else [])


def _same_family(a, b):
    """Equal family names; equal without leading particles ('Berg' / 'van der Berg'); or one
    side kept only the first word ('van' / 'van der Berg'). Never a shared prefix of letters."""
    ka, kb = norm(''.join(a)), norm(''.join(b))
    if not ka or not kb:
        return False
    if ka == kb:
        return True
    def core(words):
        words = list(words)
        while len(words) > 1 and words[0].lower() in PARTICLES:
            words.pop(0)
        return norm(''.join(words))
    if core(a) == core(b):
        return True
    short, full = (a, b) if len(a) < len(b) else (b, a)
    return len(short) == 1 and len(full) > 1 and norm(short[0]) == norm(full[0])


def _same_given(a, b):
    """Whether two given names agree; None when either is unknown."""
    if not a or not b:
        return None
    x, y = norm(a[0]), norm(b[0])
    if not x or not y:
        return None
    if INITIALS.fullmatch(a[0]) or INITIALS.fullmatch(b[0]) or min(len(x), len(y)) == 1:
        return x[0] == y[0]
    return x.startswith(y) or y.startswith(x)


def surnames_agree(a, b):
    """True/False when both first authors are known, None when either is not. Two different
    family names never agree because they share a given name: 'John Smith' and 'John Palazzo'
    disagree. An unusual reading counts only when the given name confirms it."""
    ra, rb = _author_readings(a), _author_readings(b)
    if not ra or not rb:
        return None                                   # unknown on one side: not a conflict
    for family_a, given_a, usual_a in ra:
        for family_b, given_b, usual_b in rb:
            if _same_family(family_a, family_b) and ((usual_a and usual_b) or _same_given(given_a, given_b)):
                return True
    return False


def first_author(record):
    authors = as_authors(record.get('authors'))
    return surname(authors[0]) if authors else norm(str(record.get('first_author') or ''))


def clean_pmid(value):
    value = str(value or '').strip()
    return value if value.isdigit() else ''


def clean_doi(value):
    return S.norm_doi(value) or ''


def clean_year(value):
    match = re.search(r'(?<!\d)(?:19|20)\d{2}(?!\d)', str(value or ''))
    return int(match[0]) if match else None


def norm_query(text):
    """A query as a comparison key: case, spacing and typographic quotes do not matter."""
    text = html.unescape(str(text or '')).translate(str.maketrans({'“': '"', '”': '"', '‘': "'", '’': "'", ' ': ' '}))
    return re.sub(r'\s+', '', text).casefold()


def norm_name(text):
    text = unicodedata.normalize('NFKC', html.unescape(str(text or ''))).casefold()
    return ' '.join(re.sub(r'[‐-―\-]+', '-', text).split())


def norm_journal(text):
    text = re.sub(r'^the\s+', '', str(text or '').strip(), flags=re.I)
    return norm(re.sub(r'\b(and)\b|&', ' ', text, flags=re.I))


def title_key(title):
    """A title as a comparison key in any script: case, accents, spacing and punctuation do not
    matter. (screening.norm_title keeps a-z0-9 only, so a non-Latin title has no key there.)"""
    text = unicodedata.normalize('NFKD', str(title or '')).casefold()
    return ''.join(ch for ch in text if ch.isalnum())


ACCESSION_SHAPES = ((re.compile(r'WOS:[A-Za-z0-9]+', re.I), 'web_of_science'), (re.compile(r'2-s2\.0-\d+', re.I), 'scopus'))


def accession_keys(record):
    """Database accessions with their namespace: 'scopus:2-s2.0-…' (EID), 'web_of_science:wos:…'
    (UT), 'embase:l…' (PUI), 'cinahl:…' (AN). Numbers of different databases never compare."""
    keys = {str(k).strip().lower() for k in record.get('accessions') or [] if ':' in str(k)}
    value = ''.join(str(record.get('accession') or '').split())
    if value:
        namespace = next((name for shape, name in ACCESSION_SHAPES if shape.fullmatch(value)), '') or str(record.get('accession_database') or '').strip()
        if namespace:
            keys.add(f'{namespace}:{value}'.lower())
    return keys


def source_keys(record):
    """Stable discovery provenance: the (search, record) and (file, record) of every source."""
    keys = set()
    for source in record.get('sources') or []:
        if isinstance(source, dict) and str(source.get('record') or '').strip():
            keys.update((kind, str(source[kind]), str(source['record'])) for kind in ('search', 'file') if source.get(kind))
    return keys


# ----------------------------------------------------------------------------
# What may never leave the private bucket: feed addresses and abstract text
# ----------------------------------------------------------------------------

WITHHELD = '[private feed address withheld]'
ANY_URL = re.compile(r'https?://[^\s"<>\]]+', re.I)
FEED_SHAPES = (re.compile(r'https?://[^\s"<>\]]*/rss/[^\s"<>\]]*', re.I),
               re.compile(r'https?://[^\s"<>\]/]*(?:ebsco\.com|ebscohost\.com|epnet\.com)/[^\s"<>\]]*(?:rss|feed)[^\s"<>\]]*', re.I))
ELLIPSIS = ('...', '…')
STRUCTURED = re.compile(r'(?:background|purpose|objectives?|aims?|introduction|methods?|results?|conclusions?|context|importance|rationale|'
                        r'design|setting|significance)\s*[:.]\s', re.I)
PROSE = frozenset('this these those we our was were is are has have had that which who their been be it there can may will not but however also'.split())


def _sentence(text):
    """A line that reads as running text (part of an abstract), not as a name or a citation."""
    if STRUCTURED.match(text):
        return True
    words = re.findall(r"[^\W\d_][\w'’-]*", text)
    if len(words) < 8:
        return False
    lower = sum(word[0].islower() for word in words[1:]) / (len(words) - 1)
    return lower >= 0.6 and (text.endswith(('.', '!', '?')) or bool({word.lower() for word in words} & PROSE))


def snippet_like(text):
    """Whether a line could be abstract text rather than a journal name: cut off with an
    ellipsis, longer than any journal name, or a sentence. Such a line is never published."""
    text = ' '.join(str(text or '').split())
    return bool(text) and (text.endswith(ELLIPSIS) or len(text) > 160 or _sentence(text))


def feed_secrets(addresses):
    """Every spelling that gives a configured feed away: the address, its encodings and its
    long tokens (a query value or path segment), whatever path the address has."""
    secrets = set()
    for address in addresses or ():
        address = str(address or '').strip()
        if not address:
            continue
        parts = U.urlsplit(address)
        secrets.update({address, address.split('://', 1)[-1], U.quote(address, safe=''), U.unquote(address)})
        secrets.update(value for values in U.parse_qs(parts.query).values() for value in values if len(value) >= 12)
        secrets.update(segment for segment in parts.path.split('/') if len(segment) >= 16)
    return sorted((s.lower() for s in secrets if s), key=len, reverse=True)


def redactor(addresses=()):
    """A function that removes private feed addresses from text: every configured address in
    any spelling, and anything shaped like an alert feed."""
    secrets = feed_secrets(addresses)

    def clean(text):
        text = str(text)
        if secrets and any(s in text.lower() for s in secrets):
            text = ANY_URL.sub(lambda m: WITHHELD if any(s in m[0].lower() for s in secrets) else m[0], text)
            for secret in secrets:
                text = re.sub(re.escape(secret), WITHHELD, text, flags=re.I)
        for shape in FEED_SHAPES:
            text = shape.sub(WITHHELD, text)
        return text
    return clean


def withhold(value, clean):
    """value with every string passed through a redactor; lists and dicts are walked."""
    if isinstance(value, dict):
        return {key: withhold(item, clean) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [withhold(item, clean) for item in value]
    return clean(value) if isinstance(value, str) else value


# ----------------------------------------------------------------------------
# Registry and mapping
# ----------------------------------------------------------------------------

def load_registry(root=ROOT):
    alerts = json.loads((root / REGISTRY).read_text())['alerts']
    if len({a['id'] for a in alerts}) != len(alerts):
        raise ValueError('Duplicate alert id in ' + REGISTRY)
    return alerts


def public_registry(alerts):
    """What Coverage shows: no query text, no private addresses (none are stored)."""
    keys = ('id', 'chapter', 'database', 'platform', 'strategy', 'name', 'delivery', 'set_up', 'expires', 'status')
    return [{k: a.get(k) for k in keys} for a in alerts]


# Common-core coverage (coverage_policy in the registry): which core databases each chapter is
# really searched in. Only these states count as searched; every other state is a gap.
SEARCHED = ('active', 'connected', 'configured')
DATABASE_NAMES = {'pubmed': 'PubMed', 'scopus': 'Scopus', 'psycinfo': 'APA PsycINFO', 'embase': 'Embase', 'cinahl': 'CINAHL',
                  'web_of_science': 'Web of Science', 'medline': 'MEDLINE (EBSCOhost)', 'central': 'Cochrane CENTRAL', 'cdsr': 'Cochrane reviews'}
STATE_WORDS = {'draft': 'draft translation, not validated or saved', 'not_set_up': 'no saved alert', 'missing': 'no search defined',
               'expired': 'saved alert expired', 'failed': 'last run failed', 'not_run': 'no completed run recorded'}


def load_policy(root=ROOT):
    policy = json.loads((root / REGISTRY).read_text()).get('coverage_policy') or {}
    for key in ('core_databases', 'pubmed_searches', 'alert_searches'):
        if not policy.get(key):
            raise ValueError(f'coverage_policy.{key} is missing from {REGISTRY}')
    if 'pubmed' not in policy['core_databases'] or set(policy['pubmed_searches']) != set(policy['alert_searches']):
        raise ValueError('coverage_policy must name PubMed and the same chapters for PubMed and saved alerts')
    return policy


def history_evidence(history):
    """What the published delivery history proves: ({(chapter, strategy): 'connected' | 'failed'}
    from the newest PubMed run of each search, {alert ids that have delivered at least once})."""
    newest, received = {}, set()
    for run in (history or {}).get('runs') or []:
        for chapter, part in (run.get('chapters') or {}).items():
            for row in part.get('searches') or []:
                if row.get('alert_id'):
                    if row.get('status') in ('complete', 'partial'):
                        received.add(row['alert_id'])
                elif row.get('database') == 'pubmed' and row.get('strategy'):
                    key = (chapter, row['strategy'])
                    if key not in newest or str(row.get('date') or '') > str(newest[key].get('date') or ''):
                        newest[key] = row
    return {k: 'connected' if r.get('status') in ('complete', 'baseline') else 'failed' for k, r in newest.items()}, received


def coverage_audit(alerts, policy, pubmed, received=None, today=None):
    """Core-database coverage of every chapter, from the registry and the evidence given.

    `pubmed` maps (chapter, strategy) to 'configured', 'connected' or 'failed'; a search that is
    absent is 'missing'. A saved alert counts only while it is active and unexpired: draft,
    not_set_up, expired and absent entries are gaps, and so is a core database with two
    entries for one search (nothing is guessed). `received` (alert ids that have delivered) only
    separates confirmed alerts from those still awaiting a first delivery; it never fills a gap.
    Entries outside the core are listed under `additional`, untouched."""
    today = today or now()[:10]
    core = list(policy['core_databases'])
    chapters = {}
    for chapter in policy['alert_searches']:
        databases, gaps, unconfirmed = [], [], []
        for database in core:
            cells = []
            if database == 'pubmed':
                for strategy in policy['pubmed_searches'][chapter]:
                    cells.append({'strategy': strategy, 'state': pubmed.get((chapter, strategy), 'missing')})
            else:
                for strategy in policy['alert_searches'][chapter]:
                    found = [a for a in alerts if (a['chapter'], a['database'], a['strategy']) == (chapter, database, strategy)]
                    if len(found) > 1:
                        raise ValueError(f'Several registry entries for {chapter} / {database} / {strategy}')
                    if not found:
                        cells.append({'strategy': strategy, 'state': 'missing'})
                        continue
                    alert = found[0]
                    state = alert['status'] if alert['status'] != 'active' else 'expired' if alert.get('expires') and alert['expires'] < today else 'active'
                    cell = {'strategy': strategy, 'state': state, 'alert_id': alert['id'], 'expires': alert.get('expires')}
                    if state == 'active' and received is not None:
                        cell['received'] = alert['id'] in received
                        if not cell['received']:
                            unconfirmed.append({'database': database, 'strategy': strategy, 'alert_id': alert['id']})
                    cells.append(cell)
            missing = [c for c in cells if c['state'] not in SEARCHED]
            gaps.extend({'database': database, 'strategy': c['strategy'], 'state': c['state']} for c in missing)
            databases.append({'database': database, 'searched': not missing, 'searches': cells})
        additional = [{'database': a['database'], 'strategy': a['strategy'], 'alert_id': a['id'], 'state': a['status']}
                      for a in alerts if a['chapter'] == chapter and a['database'] not in core]
        chapters[chapter] = {'complete': not gaps, 'searched': sum(d['searched'] for d in databases), 'required': len(core),
                             'databases': databases, 'gaps': gaps, 'unconfirmed': unconfirmed, 'additional': additional}
    unknown = sorted({a['chapter'] for a in alerts} - set(chapters))
    if unknown:
        raise ValueError('Registry chapters without a coverage policy: ' + ', '.join(unknown))
    return {'applies_from': policy.get('applies_from'), 'checked': today, 'core_databases': core, 'chapters': chapters}


def coverage_lines(audit):
    """The audit in plain sentences, one per chapter that has a gap; used wherever coverage is
    described (delivery scope, summary, email), so an incomplete core is always named."""
    names = ', '.join(DATABASE_NAMES.get(d, d) for d in audit['core_databases'])
    lines = []
    for chapter, part in audit['chapters'].items():
        if part['complete']:
            continue
        grouped = {}
        for gap in part['gaps']:
            grouped.setdefault((gap['database'], gap['state']), []).append(gap['strategy'])
        listed = '; '.join(f"{DATABASE_NAMES.get(db, db)} ({STATE_WORDS.get(state, state)}"
                           + (f": {', '.join(found)}" if len(found) < len(next(d for d in part['databases'] if d['database'] == db)['searches']) else '') + ')'
                           for (db, state), found in grouped.items())
        lines.append(f"{chapter.capitalize()}: core coverage INCOMPLETE, {part['searched']} of {part['required']} core databases searched. Not searched: {listed}.")
    if not lines:
        lines.append(f'All chapters are searched in every core database ({names}).')
    waiting = sum(len(part['unconfirmed']) for part in audit['chapters'].values())
    if waiting:
        lines.append(f'{waiting} saved alerts have not delivered yet, so their set-up is unconfirmed.')
    return lines


def pubmed_configured():
    """(chapter, strategy) -> 'configured' for every PubMed search the monthly re-query runs."""
    import monthly_search
    return {(spec['chapter'], spec['strategy']): 'configured' for spec in monthly_search.queries()}


def coverage_report(root=ROOT, publish=False):
    """(audit, text). The static audit: PubMed searches as configured, overlaid with the newest
    published run of each, and the saved-alert registry. `publish` refreshes the registry copy
    and the audit in explorer/monthly-search.json without touching any run."""
    path = root / 'explorer/monthly-search.json'
    history = json.loads(path.read_text()) if path.exists() else {'runs': []}
    alerts, policy = load_registry(root), load_policy(root)
    ran, received = history_evidence(history)
    audit = coverage_audit(alerts, policy, {**pubmed_configured(), **ran}, received)
    rows = []
    for chapter, part in audit['chapters'].items():
        rows.append(f"{chapter}: {'complete' if part['complete'] else 'INCOMPLETE'} ({part['searched']}/{part['required']} core databases)")
        for entry in part['databases']:
            for cell in entry['searches']:
                waiting = ' (awaiting first alert)' if cell.get('received') is False else ''
                rows.append(f"  {'ok ' if cell['state'] in SEARCHED else 'GAP'} {entry['database']:<15} {cell['strategy']:<38} {cell['state']}{waiting}")
        rows.extend(f"  +   {extra['database']:<15} {extra['strategy']:<38} {extra['state']} (additional source)" for extra in part['additional'])
    if publish:
        history['alerts'], history['coverage'] = public_registry(alerts), audit
        path.write_text(json.dumps(history, ensure_ascii=False, indent=2) + '\n')
    return audit, '\n'.join(rows + coverage_lines(audit))


def platform_of(sender, text):
    """The vendor platform implied by the original sender, else by the message itself."""
    domain = str(sender or '').rsplit('@', 1)[-1].strip('> ').lower()
    for known, platform in PLATFORM_DOMAINS.items():
        if domain == known or domain.endswith('.' + known):
            return platform
    # e.g. elsevier.com sends both Scopus and Embase alerts: the subject line decides, then the
    # opening of the message. Two products named in the same window settle nothing.
    text = str(text or '').lower()
    for window in (text.split('\n', 1)[0], text[:1500], text[:6000]):
        found = {p for p, words in (('web_of_science', ('web of science',)), ('scopus', ('scopus',)), ('embase', ('embase',)),
                                    ('ebscohost', ('ebscohost', 'ebsco '))) if any(w in window for w in words)}
        if found:
            return found.pop() if len(found) == 1 else None
    return None


NO_MATCH = 'no saved alert matches this message'
CONFLICT = 'query text and alert name point to different saved alerts'


def alert_readings(alerts, platform, text):
    """(saved alerts the text could mean, reason when that is not exactly one), whatever their
    status: query text first (within the implied platform), then alert name or alias."""
    pool = [a for a in alerts if not platform or a['platform'] == platform]
    body_query, body_name = norm_query(text), norm_name(text)
    by_query = [a for a in pool if len(norm_query(a['query'])) >= 40 and norm_query(a['query']) in body_query]
    named = []
    for a in pool:
        lengths = [len(n) for n in (norm_name(x) for x in [a['name'], *a.get('aliases', [])])
                   if n and re.search(r'(?<![a-z0-9])' + re.escape(n) + r'(?![a-z0-9.]*[a-z0-9])', body_name)]
        if lengths:
            named.append((max(lengths), a))
    longest = max((n for n, _ in named), default=0)
    by_name = [a for n, a in named if n == longest]   # the most specific name wins; ties stay ambiguous
    if by_query and by_name:
        chosen = [a for a in by_query if a in by_name]
        if not chosen:
            return [], CONFLICT
    else:
        chosen = by_query or by_name
    if not chosen:
        return [], NO_MATCH
    if len(chosen) > 1:
        return chosen, 'ambiguous: ' + ', '.join(sorted(a['id'] for a in chosen))
    return chosen, None


def map_alert(alerts, platform, text, pinned=None):
    """(alert, reason). Exactly one active registry entry or quarantine. Conflicting signals,
    several candidates and alerts that are not active all quarantine, with the reason."""
    if pinned:
        alert = {a['id']: a for a in alerts}.get(pinned)
        if not alert:
            return None, f'unknown alert id {pinned}'
        return (alert, None) if alert['status'] == 'active' else (None, f'alert {pinned} is {alert["status"]}')
    chosen, reason = alert_readings(alerts, platform, text)
    if reason:
        return None, reason
    alert = chosen[0]
    if alert['status'] != 'active':
        return None, f'alert {alert["id"]} is {alert["status"]}'
    return alert, None


def feed_refusal(alerts, alert, channel):
    """Why a fetched feed must not be delivered under its configured alert, or None.

    The feed's own title and description are read like a message. A feed that names a draft
    alert, another alert, or gives conflicting signals is refused whatever feeds.json says."""
    chosen, reason = alert_readings(alerts, alert['platform'], channel)
    if reason == NO_MATCH or alert['id'] in {a['id'] for a in chosen}:
        return None                                    # says nothing, or names (among others) the configured alert
    if reason == CONFLICT:
        return 'feed channel: ' + reason
    if len(chosen) == 1 and chosen[0]['status'] != 'active':
        return f'feed title names a different saved alert: alert {chosen[0]["id"]} is {chosen[0]["status"]}'
    return 'feed title names a different saved alert'


# ----------------------------------------------------------------------------
# MIME, HTML and links
# ----------------------------------------------------------------------------

URL = re.compile(r'<?(https?://[^\s<>"\]]+)>?')


def unwrap_link(url):
    """Microsoft Safe Links wraps every address; keep the address the vendor sent."""
    for _ in range(3):
        parts = U.urlsplit(url)
        if not (parts.hostname or '').lower().endswith('safelinks.protection.outlook.com'):
            break
        inner = U.parse_qs(parts.query).get('url')
        if not inner:
            break
        url = inner[0]
    return url


class _Text(HTMLParser):
    SKIP = {'script', 'style', 'head', 'title'}
    PARA = {'p', 'table', 'hr', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'blockquote'}
    LINE = {'br', 'tr', 'li', 'div', 'td', 'th', 'dt', 'dd'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip, self.links = [], 0, []

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP: self.skip += 1
        elif tag in self.PARA: self.out.append('\n\n')
        elif tag in self.LINE: self.out.append('\n')
        elif tag == 'a': self.links.append(dict(attrs).get('href') or '')

    def handle_endtag(self, tag):
        if tag in self.SKIP: self.skip = max(0, self.skip - 1)
        elif tag in self.PARA: self.out.append('\n\n')
        elif tag in self.LINE and tag != 'br': self.out.append('\n')
        elif tag == 'a' and self.links:
            link = self.links.pop()
            if link.startswith('http') and not self.skip: self.out.append(f' <{link}>')

    def handle_data(self, data):
        if not self.skip: self.out.append(data)


def tidy(text):
    text = URL.sub(lambda m: '<' + unwrap_link(m[1]) + '>', str(text or '').replace('\r\n', '\n').replace('\r', '\n').replace(' ', ' '))
    lines = [' '.join(line.split()) for line in text.split('\n')]
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(lines)).strip()


def html_to_text(markup):
    parser = _Text()
    parser.feed(str(markup or ''))
    return tidy(''.join(parser.out))


def _content(part):
    try:
        return part.get_content()
    except (LookupError, UnicodeError, ValueError):
        payload = part.get_payload(decode=True) or b''
        return payload.decode('utf-8', 'replace')


FORWARD_HEAD = re.compile(r'^>?\s*From:\s*(?P<sender>.+)$(?P<rest>(?:\n.*){0,6}?)\n>?\s*Subject:\s*(?P<subject>.+)$', re.M)


def _outer_export_attachments(part, skip):
    """Collect RIS/NBIB/CSV exports attached alongside an unwrapped .eml forward wrapper."""
    if part is skip:
        return []
    if part.is_multipart():
        if part.get_content_type() == 'message/rfc822':
            return []
        found = []
        for child in part.get_payload():
            found.extend(_outer_export_attachments(child, skip))
        return found
    name = str(part.get_filename() or '')
    if name.lower().endswith('.eml'):
        return []
    if name or part.get_content_disposition() == 'attachment':
        payload = part.get_payload(decode=True) or b''
        if export_format(name, payload):
            return [(name, payload)]
    return []


def read_message(raw):
    """The alert inside a captured message: unwraps attached and inline (Outlook) forwards."""
    outer = email.message_from_bytes(raw, policy=email.policy.default)
    message, forwarded, unwrapped = outer, False, None
    for part in outer.walk():
        inner = None
        if part.get_content_type() == 'message/rfc822':
            payload = part.get_payload()
            inner = payload[0] if isinstance(payload, list) and payload else None
        elif str(part.get_filename() or '').lower().endswith('.eml'):
            inner = email.message_from_bytes(part.get_payload(decode=True) or b'', policy=email.policy.default)
        if inner is not None:
            message, forwarded, unwrapped = inner, True, part
            break
    texts, attachments = [], []
    for part in message.walk():
        if part.is_multipart() or part.get_content_type() == 'message/rfc822':
            continue
        name = str(part.get_filename() or '')
        kind = part.get_content_type()
        if name or part.get_content_disposition() == 'attachment':
            attachments.append((name, part.get_payload(decode=True) or b''))
        elif kind == 'text/plain':
            texts.append(tidy(_content(part)))
        elif kind == 'text/html':
            texts.append(html_to_text(_content(part)))
    if forwarded and unwrapped is not None:
        attachments.extend(_outer_export_attachments(outer, unwrapped))
    sender = email.utils.parseaddr(str(message.get('From') or ''))[1].lower()
    subject = ' '.join(str(message.get('Subject') or '').split())
    if not forwarded:
        # A manual forward quotes the original headers at the top of the body.
        for index, text in enumerate(texts):
            head = FORWARD_HEAD.search(text[:4000])
            quoted = re.search(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+', head['sender']) if head else None
            if head and (re.match(r'\s*(fw|fwd)\s*:', subject, re.I) or (quoted and platform_of(quoted[0], ''))):
                forwarded = True
                sender = quoted[0].lower() if quoted else sender
                subject = head['subject'].strip()
                rest = text[head.end():]
                blank = rest.find('\n\n')
                texts[index] = rest[blank:].strip() if blank >= 0 else rest.strip()
    return dict(message_id=str(message.get('Message-ID') or '').strip(), subject=subject, sender=sender,
                texts=[t for t in texts if t], attachments=attachments, forwarded=forwarded)


# ----------------------------------------------------------------------------
# Parsers: each returns (records, expected_total, truncated)
# ----------------------------------------------------------------------------

LABEL = re.compile(r'^(title|authors?|author\(s\)|by|source|source title|journal|publication|published in|abstract|summary|doi|pmid|pubmed id|'
                   r'accession number|an|pui|eid|year|publication year|publication date|date|published|database|link|persistent link|url|'
                   r'document type|subjects?|keywords?|author keywords|index terms|issn|language|affiliations?)\s*:\s*(.*)$', re.I)
CANON = {'author': 'authors', 'author(s)': 'authors', 'by': 'authors', 'source': 'journal', 'source title': 'journal', 'publication': 'journal',
         'published in': 'journal', 'summary': 'abstract', 'pubmed id': 'pmid', 'accession number': 'accession', 'an': 'accession',
         'pui': 'accession', 'eid': 'accession', 'publication year': 'year', 'publication date': 'year', 'date': 'year', 'published': 'year',
         'persistent link': 'link', 'url': 'link'}
FOOTER = re.compile(r'^(view all|see all|view (the )?(full|more|these)|manage (your )?(alerts?|saved)|to (stop|unsubscribe|modify|edit)|unsubscribe|'
                    r'you (are )?receiv|this (e-?mail|message|alert) (was|is|has)|copyright|©|search (query|terms?|criteria|history|string)\b|'
                    r'terms (of use|and conditions)|privacy (policy|statement))', re.I)
SHOWING = re.compile(r'Showing\s+([\d,]+)\s+of\s+(?:the\s+)?([\d,]+)', re.I)
SUMMARY_LINK = re.compile(r'/wos/[^/\s]+/summary/', re.I)
ZERO = re.compile(r'\b(?:no|0|zero)\s+new\s+(?:results?|records?|documents?|articles?)\b|\bno\s+(?:results?|records?)\s+(?:were\s+)?found\b', re.I)
MONTHS = 'jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|spring|summer|autumn|fall|winter'


def _number(match, group=1):
    return int(match[group].replace(',', '')) if match else None


def split_authors(text):
    text = re.sub(r'\s*(?:,\s*)?et al\.?$', '', ' '.join(str(text or '').split()))
    if not text:
        return []
    if ';' in text:
        parts = text.split(';')
    else:
        parts = [p for p in text.split(',')]
        initials = lambda p: re.fullmatch(r'\s*(?:[A-Z]\.?[\s\-]?){1,4}\s*', p)
        paired = len(parts) >= 2 and len(parts) % 2 == 0
        if paired and ((all(initials(p) for p in parts[1::2]) and not any(initials(p) for p in parts[::2]))    # "Smith, J., Jones, K."
                       or all(len(p.split()) == 1 for p in parts)):                                           # "Garcia, Maria"
            parts = [f'{a.strip()}, {b.strip()}' for a, b in zip(parts[::2], parts[1::2])]
    return [p.strip() for p in parts if p.strip()]


def block_record(lines, order=('title', 'authors', 'journal', 'abstract')):
    """One record from the lines of a listing: labelled fields first, then position."""
    fields, loose, urls, last, opening = {}, [], [], None, True
    for raw in lines:
        urls += [unwrap_link(u) for u in URL.findall(raw)]
        line = ' '.join(URL.sub(' ', raw).split())
        if not line:
            last = None if last != 'abstract' else last
            continue
        labelled = LABEL.match(line)
        if labelled and opening and labelled[1].lower() != 'title':
            labelled = None                                # a title such as "Language: ..." is not a field label
        opening = False
        if labelled:
            last = CANON.get(labelled[1].lower(), labelled[1].lower())
            fields[last] = (fields.get(last, '') + ' ' + labelled[2]).strip() if last in ('abstract',) else labelled[2].strip()
        elif last == 'abstract':
            fields['abstract'] = (fields['abstract'] + ' ' + line).strip()
        else:
            loose.append(line)
            last = None
    missing, spill = [k for k in order if k not in fields], []
    for index, key in enumerate(missing):
        if not loose:
            break
        final = index == len(missing) - 1
        value = ' '.join(loose) if final else loose[0]
        if (key == 'journal' and snippet_like(value)) or (key == 'authors' and _sentence(value)):
            # Ambiguous or abstract-like text is never published as a journal or an author:
            # the field stays empty and the line stays with the private abstract.
            if final:
                spill, loose = loose, []
            continue
        fields[key] = value
        loose = [] if final else loose[1:]
    if spill:
        fields['abstract'] = ' '.join([fields.get('abstract', ''), *spill]).strip()
    title = re.sub(r'^\d{1,3}[.)]\s+', '', fields.get('title', '')).strip()
    if not title:
        return None
    journal_line = fields.get('journal', '')
    journal = re.split(r'\s*[,;.(]\s*(?=(?:vol\b|volume\b|\d|\(|(?:' + MONTHS + r')[a-z]*\.?\s*\d))|\s+(?=(?:19|20)\d{2}\b)', journal_line, maxsplit=1, flags=re.I)[0].strip(' .,;')
    everything = ' '.join([*lines, *urls])
    doi = clean_doi(fields.get('doi')) or clean_doi((re.search(r'\b10\.\d{4,9}/[^\s"<>]+', everything) or [''])[0])
    accession = fields.get('accession', '').strip()
    for pattern in (r'\bWOS:[A-Za-z0-9]+', r'\b2-s2\.0-\d+'):
        found = re.search(pattern, everything)
        if found and not accession:
            accession = found[0]
    link = fields.get('link') or next((u for u in urls if not SUMMARY_LINK.search(u)), '')
    if SUMMARY_LINK.search(link):
        link = ''                                          # a result-list address is not this record's address
    abstract = fields.get('abstract', '').strip()
    record = dict(title=title, authors=split_authors(fields.get('authors')), journal=journal,
                  year=clean_year(fields.get('year')) or clean_year(journal_line[len(journal):]),
                  doi=doi, pmid=clean_pmid(fields.get('pmid')), abstract=abstract, source_url=link)
    if accession:
        record['accession'] = accession
    return record


def listing(text, order):
    """Numbered ('1. Title') or 'Title:'-labelled records up to the footer."""
    groups, current = [], None
    for line in text.split('\n'):
        numbered = re.match(r'^(\d{1,3})[.)](?:\s+(.*))?$', line)
        titled = re.match(r'^title\s*:', line, re.I)
        if current is not None and FOOTER.match(line):
            break
        if (numbered and int(numbered[1]) == len(groups) + 1) or (titled and (current is None or any(re.match(r'^title\s*:', x, re.I) for x in current))):
            current = [(numbered[2] or '') if numbered else line]
            groups.append(current)
        elif current is not None:
            current.append(line)
    return [r for r in (block_record(g, order) for g in groups) if r]


# Vendor lifecycle mail (an alert was created, modified, renewed, confirmed, is expiring) is
# about the alert, not from it. It is filed without a search record, but only while nothing in
# it reads like a result: a 0-hit or cut-off alert must never be mistaken for one.
VENDORS = ('ebscohost', 'web_of_science', 'scopus', 'embase')
VENDOR_WORDS = {'ebscohost': ('ebsco',), 'web_of_science': ('web of science', 'clarivate'), 'scopus': ('scopus',), 'embase': ('embase',)}
IMAGE_SUFFIXES = {'.png', '.jpg', '.jpeg', '.gif', '.svg', '.ico', '.bmp', '.webp'}
RESULT_MARKERS = (ZERO, SHOWING, re.compile(r'\bhas\s+[\d,]+\s+new\s+records?', re.I),
                  re.compile(r'\bfound\s+[\d,]+\b', re.I),
                  re.compile(r'\b[\d,]+\s+documents?\s+(?:were|was)\s+found\b', re.I),
                  re.compile(r'\b[\d,]+\s+(?:new\s+)?(?:results?|records?|documents?|articles?)\b', re.I),
                  re.compile(r'\b(?:results?|records?|articles?|documents?)\s*:\s*\d', re.I),
                  re.compile(r'^\s*\d{1,3}[.)]\s+\S', re.M), re.compile(r'^\s*Title\s*:', re.I | re.M),
                  re.compile(r'/full-record/|record/display\.uri|embase\.com/records|linkprocessor/plink', re.I))
NOTICE_KINDS = {'creation': 'vendor alert creation notification', 'modification': 'vendor alert modification notification',
                'deletion': 'vendor alert deletion notification', 'renewal': 'vendor alert renewal notification',
                'expiry': 'vendor alert expiry notification', 'subscribed': 'vendor subscription confirmation',
                'unsubscribed': 'vendor unsubscription confirmation'}
# Same-clause alert reference: never crosses a non-version period, colon, semicolon or "account".
_ALERT_LINE = r'\b(?:(?:saved\s+|e-?mail\s+)?search\s+|e-?mail\s+)?alert\b(?:(?!\baccount\b)(?:\.(?=\d)|[^.\n:;])){0,120}?'
_ALERT_MULTI = r'\b(?:(?:saved\s+|e-?mail\s+)?search\s+|e-?mail\s+)?alert\b(?:(?!\baccount\b)(?:\.(?=\d)|[^.:;])){0,250}?'
_EXPIRY = _ALERT_LINE + r'\b(?:will\s+expire|is\s+about\s+to\s+expire|has\s+expired|expires\s+(?:on|in|soon))\b'
_ELSEVIER = (('creation', _ALERT_LINE + r'\b(?:has\s+been|was)\s+(?:successfully\s+)?(?:created|set\s+up|saved|activated)\b'),
             ('creation', r'\byou\s+have\s+(?:successfully\s+)?(?:created|set\s+up|saved)\s+(?:an?|the|your)\b[^\n.;:]{0,80}?\balert\b'),
             ('modification', _ALERT_LINE + r'\b(?:has\s+been|was)\s+(?:successfully\s+)?(?:modified|updated|edited|changed)\b'),
             ('deletion', _ALERT_LINE + r'\b(?:has\s+been|was)\s+(?:successfully\s+)?(?:deleted|removed|cancelled|canceled)\b'),
             ('expiry', _EXPIRY),
             ('subscribed', r'\bconfirm(?:ing|ation\s+of|s)?\s+your\s+(?:subscription|(?:search\s+|e-?mail\s+)?alert)\b'),
             ('subscribed', r'\byou\s+have\s+(?:been\s+)?(?:successfully\s+)?subscribed\s+to\b[^\n.;:]{0,80}?\balert\b'))
# (kind, pattern); the first group, when it captures, names the kind (EBSCO's subject line).
NOTICE_PATTERNS = {
    'ebscohost': (('', r'\bEBSCO\s+search\s+alert\s+(creation|modification|deletion|renewal|expiration)\s+notification\b'),
                  ('creation', r'\bA\s+search\s+alert\s+(?:has\s+been|was)\s+created\s+for\b'),
                  ('creation', _ALERT_MULTI + r'\b(?:has\s+been|was)\s+created\b'),
                  ('modification', _ALERT_MULTI + r'\b(?:has\s+been|was)\s+modified\b'),
                  ('deletion', _ALERT_MULTI + r'\b(?:has\s+been|was)\s+deleted\b'),
                  ('renewal', _ALERT_MULTI + r'\b(?:has\s+been|was)\s+renewed\b'),
                  ('expiry', r'\balert\s+will\s+expire\b'), ('expiry', _EXPIRY)),
    'web_of_science': (('unsubscribed', r'\bWeb\s+of\s+Science\s+Alert\s*[-–—:]\s*confirming\s+your\s+unsubscription\b'),
                       ('unsubscribed', r'\byou\s+have\s+been\s+(?:successfully\s+)?unsubscribed\s+from\b[^\n.;:]{0,80}?\balert\b'),
                       ('subscribed', r'\bWeb\s+of\s+Science\s+Alert\s*[-–—:]\s*confirming\s+your\s+subscription\b'),
                       ('subscribed', r'\bYou\s+have\s+been\s+subscribed\s+to\s+an\s+alert\b'),
                       ('subscribed', r'\bhas\s+signed\s+you\s+up\s+to\s+receive\s+a\s+Saved\s+search\s+alert\b')),
    'scopus': _ELSEVIER, 'embase': _ELSEVIER}
NOTICE_PATTERNS = {vendor: tuple((kind, re.compile(pattern, re.I)) for kind, pattern in patterns) for vendor, patterns in NOTICE_PATTERNS.items()}
EBSCO_KINDS = {'expiration': 'expiry'}


def _strip_footer(text):
    """Drop trailing vendor footer boilerplate before testing notice wording."""
    kept = []
    for line in str(text or '').split('\n'):
        if FOOTER.match(line.strip()):
            break
        kept.append(line)
    return '\n'.join(kept)


def _has_non_image_attachment(attachments):
    for name, raw in attachments or ():
        if export_format(name, raw):
            return True
        if Path(str(name or '')).suffix.lower() not in IMAGE_SUFFIXES:
            return True
    return False


def administrative_notice(message, platform):
    """Why a message is vendor housekeeping about a saved alert (set up, modified, renewed,
    subscription confirmed, expiring) and not a delivery of results, else ''.

    Every condition must hold: no export or non-image attachment; a vendor alert system named by
    the platform, the sender or the subject; no result marker or vendor-parser hit of any kind;
    and an explicit lifecycle or confirmation wording before any email footer. Anything else is
    parsed as results."""
    if _has_non_image_attachment(message.get('attachments')):
        return ''
    subject = str(message.get('subject') or '')
    texts = list(message.get('texts') or [])
    text = '\n'.join([subject, *texts])
    if any(marker.search(text) for marker in RESULT_MARKERS):
        return ''
    vendors = [platform] if platform in VENDORS else []
    if not vendors:
        named = platform_of(message.get('sender'), '')
        vendors = [named] if named in VENDORS else [v for v in VENDORS if any(w in subject.lower() for w in VENDOR_WORDS[v])]
    notice_text = '\n'.join([subject, *(_strip_footer(part) for part in texts)])
    for vendor in vendors:
        parser = EMAIL_PARSERS.get(vendor)
        if parser and any(parsed or expected is not None for parsed, expected, _ in (parser(part) for part in ([*texts, text]))):
            return ''
        for kind, pattern in NOTICE_PATTERNS[vendor]:
            found = pattern.search(notice_text)
            if found:
                word = (found.group(1).lower() if pattern.groups else kind)
                return NOTICE_KINDS[EBSCO_KINDS.get(word, word)]
    return ''


def _wos_shape(lines):
    """A regrouped block must look like title / journal / snippet before it is trusted."""
    return bool(lines) and not lines[0].endswith(ELLIPSIS) and (len(lines) < 3 or (snippet_like(lines[-1]) and not snippet_like(lines[1])))


def parse_wos(text):
    """Web of Science saved-search alert: 'has N new record(s)', 'Showing X of the Y', then
    one block per record (title, journal, snippet), closed by the footer or by 'Showing X of
    the Y' again. A line that may be snippet text is never taken for the journal."""
    total = _number(re.search(r'\bhas\s+([\d,]+)\s+new\s+records?', text, re.I))
    showing = SHOWING.search(text)
    shown, expected = _number(showing), total if total is not None else _number(showing, 2)
    anchor = showing or re.search(r'\bhas\s+[\d,]+\s+new\s+records?[^\n]*', text, re.I)
    if not anchor:
        return [], (0 if ZERO.search(text) else None), not ZERO.search(text)
    body = text[anchor.end():]
    body = body[body.find('\n') + 1:] if '\n' in body else ''
    blocks, kept = [], []
    for line in body.split('\n'):
        if FOOTER.match(line.strip()) or SHOWING.match(line.strip()):
            break                                          # the count line repeats under the last record
        if line.strip():
            kept.append(line.strip())
        elif kept:
            blocks.append(kept)
            kept = []
    if kept:
        blocks.append(kept)
    # Address-only blocks belong to the record above them.
    merged = []
    for block in blocks:
        if merged and all(not URL.sub('', line).strip() for line in block):
            merged[-1].extend(block)
        else:
            merged.append(block)
    worded = lambda block: [line for line in block if URL.sub('', line).strip()]
    regrouped = None
    if merged and all(len(worded(b)) == 1 for b in merged) and shown and len(merged) in (2 * shown, 3 * shown):
        size = len(merged) // shown                       # one line per block: regroup by record
        regrouped = [sum(merged[i:i + size], []) for i in range(0, len(merged), size)]
    elif len(merged) == 1 and shown and shown > 1 and len(worded(merged[0])) == 3 * shown:
        regrouped, count = [], 0                           # no blank lines at all: three lines per record
        for line in merged[0]:
            if URL.sub('', line).strip():
                if count % 3 == 0:
                    regrouped.append([])
                count += 1
            if regrouped:
                regrouped[-1].append(line)
    if regrouped and all(_wos_shape(worded(block)) for block in regrouped):
        merged = regrouped                                 # otherwise nothing is guessed: the alert stays partial
    records = []
    for block in merged:
        record = block_record(block, ('title', 'journal', 'abstract'))
        if record and len(worded(block)) >= 2:
            if record['abstract']:
                record['abstract_truncated'] = True        # the email carries a snippet, not the abstract
            records.append(record)
    truncated = bool((expected and len(records) < expected) or (shown is not None and len(records) != shown and expected != len(records)))
    return records, expected, truncated


def _totals(text, patterns):
    for pattern in patterns:
        found = re.search(pattern, text, re.I)
        if found:
            return _number(found)
    return 0 if ZERO.search(text) else None


def parse_scopus(text):
    """Scopus search alert: the email lists at most the first 25 documents."""
    expected = _totals(text, (r'([\d,]+)\s+new\s+(?:results?|documents?|records?)', r'\bfound\s+([\d,]+)\b', r'\b([\d,]+)\s+documents?\s+(?:were|was)\s+found'))
    showing = SHOWING.search(text)
    if showing and expected is None:
        expected = _number(showing, 2)
    records = listing(text, ('title', 'authors', 'journal', 'abstract'))
    truncated = bool((expected and len(records) < expected) or (showing and _number(showing) < _number(showing, 2))
                     or (expected is None and (len(records) >= 25 or not records)))
    return records, expected, truncated


def parse_embase(text):
    expected = _totals(text, (r'([\d,]+)\s+new\s+(?:results?|records?|documents?)', r'\bresults?\s*:\s*([\d,]+)', r'\b([\d,]+)\s+(?:results?|records?)\b'))
    records = listing(text, ('title', 'authors', 'journal', 'abstract'))
    return records, expected, bool((expected and len(records) < expected) or (expected is None and not records))


def parse_ebsco(text):
    expected = _totals(text, (r'([\d,]+)\s+new\s+(?:results?|records?|articles?)', r'\b(?:results?|records?|articles?)\s*:\s*([\d,]+)', r'\b([\d,]+)\s+(?:results?|records?|articles?)\b'))
    records = listing(text, ('title', 'authors', 'journal', 'abstract'))
    return records, expected, bool((expected and len(records) < expected) or (expected is None and not records))


EMAIL_PARSERS = {'web_of_science': parse_wos, 'scopus': parse_scopus, 'embase': parse_embase, 'ebscohost': parse_ebsco}
CSV_FIELDS = {'title': ('title', 'article title', 'document title', 'ti'), 'authors': ('authors', 'author', 'author names', 'author full names', 'au'),
              'year': ('year', 'publication year', 'py', 'date', 'publication date'), 'journal': ('source title', 'journal', 'publication', 'source', 'publication title', 'so'),
              'doi': ('doi', 'di'), 'pmid': ('pubmed id', 'pmid', 'pm'), 'abstract': ('abstract', 'ab'),
              'accession': ('eid', 'accession number', 'an', 'ut (unique wos id)', 'ut', 'pui')}


def export_format(name, raw):
    suffix = Path(str(name or '')).suffix.lower()
    if suffix in ('.ris', '.nbib', '.csv'):
        return suffix[1:]
    head = raw[:2000].decode('utf-8', 'replace').lstrip('﻿')
    if suffix in ('.txt', '') and re.search(r'^PMID\s*-', head, re.M): return 'nbib'
    if suffix in ('.txt', '') and re.search(r'^TY\s+-', head, re.M): return 'ris'
    return None


TAGGED = re.compile(r'^([A-Z0-9]{2,4})\s*-\s?')


def _orphans(text, nbib):
    """Groups of tagged lines that belong to no record (a RIS record without TY, an NBIB
    record without PMID). The tagged reader drops or misfiles them without a word."""
    count = 0
    if nbib:
        for block in re.split(r'\n\s*\n', text.lstrip('\ufeff').replace('\r\n', '\n')):
            tags = [m[1] for m in map(TAGGED.match, block.split('\n')) if m]
            count += bool(tags) and 'PMID' not in tags
        return count
    inside = orphan = False
    for line in text.lstrip('\ufeff').splitlines():
        tag = TAGGED.match(line)
        if not tag:
            continue
        if tag[1] in ('TY', 'ER'):
            inside, orphan = tag[1] == 'TY', False
        elif not inside and not orphan:
            count, orphan = count + 1, True
    return count


def read_export(raw, name='', fmt=None):
    """(records, rejected rows) of a RIS, NBIB or CSV export. A row with no title, or one that
    belongs to no record, is rejected and counted, never dropped silently."""
    fmt = fmt or export_format(name, raw)
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        text = raw.decode('latin-1')
    rows, rejected = [], 0
    if fmt in ('ris', 'nbib'):
        rejected = _orphans(text, fmt == 'nbib')
        for tagged in tagged_records(text, fmt == 'nbib'):
            row = convert(tagged, fmt == 'nbib')
            if not str(row.get('title') or '').strip():
                rejected += 1
                continue
            row['doi'] = clean_doi(row['doi'])
            accession = next((tagged[t][0] for t in ('AN', 'UT', 'ID') if tagged.get(t)), '')
            if accession and fmt == 'ris':
                row['accession'] = accession
            row['source_url'] = next((u for u in tagged.get('UR', []) + tagged.get('L2', []) if u.startswith('http')), '')
            rows.append(row)
    elif fmt == 'csv':
        reader = csv.DictReader(io.StringIO(text))
        columns = {str(c).strip().lower(): c for c in reader.fieldnames or []}
        pick = {field: next((columns[n] for n in names if n in columns), None) for field, names in CSV_FIELDS.items()}
        if not pick['title']:
            raise ValueError('CSV export has no title column')
        for line in reader:
            value = lambda field: str(line.get(pick[field]) or '').strip() if pick[field] else ''
            row = dict(title=value('title'), authors=split_authors(value('authors')), year=clean_year(value('year')), journal=value('journal'),
                       doi=clean_doi(value('doi')), pmid=clean_pmid(value('pmid')), abstract=value('abstract'), source_url='')
            if value('accession'):
                row['accession'] = value('accession')
            if row['title']:
                rows.append(row)
            elif any(str(cell or '').strip() for cell in line.values() if not isinstance(cell, list)):
                rejected += 1
    else:
        raise ValueError('Unsupported export format; use RIS, NBIB or CSV')
    return rows, rejected


def parse_export(raw, name='', fmt=None):
    """A RIS, NBIB or CSV export (attachment or manual upload): (records, rows in the file,
    partial). A file with no usable record is refused, never read as 'nothing new'; a file
    with rejected rows is partial."""
    rows, rejected = read_export(raw, name, fmt)
    if not rows:
        raise ValueError('Export is empty' if not raw.strip() else f'Export holds no usable record ({rejected} rows rejected)')
    return rows, len(rows) + rejected, bool(rejected)


def parse_email(platform, message):
    """Prefer structured attachments; a vendor attachment cap does not prove completeness."""
    best = ([], None, True)
    for name, raw in message['attachments']:
        fmt = export_format(name, raw)
        if fmt:
            rows, total, partial = parse_export(raw, name, fmt)
            if len(rows) > len(best[0]):
                best = (rows, total, partial)
    parser = EMAIL_PARSERS[platform]
    from_body = ([], None, True)
    for text in message['texts']:
        result = parser(text)
        if len(result[0]) > len(from_body[0]) or (not from_body[0] and from_body[1] is None):
            from_body = result
    if best[0]:
        expected = from_body[1] if from_body[1] is not None else best[1]
        capped = platform == 'embase' and len(best[0]) >= 500
        if capped and from_body[1] is None:
            expected = None
        return best[0], expected, bool(capped or best[2] or (expected and len(best[0]) < expected))
    return from_body


def _local(tag):
    return tag.rsplit('}', 1)[-1].lower()


def _channel(raw, names):
    root = ET.fromstring(raw)
    channel = next((e for e in root.iter() if _local(e.tag) == 'channel'), root)
    return [' '.join(''.join(e.itertext()).split()) for e in channel if _local(e.tag) in names]


def rss_channel_title(raw):
    return next(iter(_channel(raw, ('title',))), '')


def rss_channel_text(raw):
    """What a feed says about itself (title and description, where EBSCOhost puts the query)."""
    return '\n'.join(html_to_text(html.unescape(part)) for part in _channel(raw, ('title', 'description', 'subtitle')) if part)


def parse_rss(raw):
    """EBSCOhost alert feed (RSS 2.0). A 'No records found' item is the empty placeholder."""
    root = ET.fromstring(raw)
    records = []
    for item in (e for e in root.iter() if _local(e.tag) == 'item'):
        values = {}
        for child in item:
            values.setdefault(_local(child.tag), []).append(' '.join(''.join(child.itertext()).split()))
        title = next(iter(values.get('title', [])), '')
        if not title or norm(title) in ('norecordsfound', 'noresultsfound', 'norecords', 'noresults'):
            continue
        described = html_to_text(html.unescape(next(iter(values.get('description', [])), '')))
        parsed = block_record(['Title: ' + title, *described.split('\n')], ('title', 'abstract')) or dict(title=title)
        link = next((v for v in values.get('link', []) if v.startswith('http')), '')
        identifiers = ' '.join(values.get('doi', []) + values.get('identifier', []) + [described, link])
        authors = values.get('creator', []) or values.get('author', [])
        published = next(iter(values.get('publicationdate', []) + values.get('coverdate', [])), '')
        record = dict(title=title, authors=[a.strip() for group in authors for a in group.split(';') if a.strip()] or parsed.get('authors') or [],
                      journal=next(iter(values.get('publicationname', []) + values.get('source', [])), '') or parsed.get('journal', ''),
                      year=clean_year(published) or parsed.get('year'), doi=parsed.get('doi') or clean_doi((re.search(r'\b10\.\d{4,9}/[^\s"<>]+', identifiers) or [''])[0]),
                      pmid=parsed.get('pmid', ''), abstract=parsed.get('abstract', ''), source_url=unwrap_link(link),
                      feed_date=next(iter(values.get('pubdate', [])), ''),
                      guid=next(iter(values.get('guid', [])), '') or link or title)
        if parsed.get('accession'):
            record['accession'] = parsed['accession']
        records.append(record)
    return records, None, False


# ----------------------------------------------------------------------------
# Staged records, publication window, enrichment
# ----------------------------------------------------------------------------

def is_truncated(record):
    text = str(record.get('abstract') or '').rstrip()
    return bool(record.get('abstract_truncated')) or text.endswith(ELLIPSIS)


def stage(record, alert, batch, position, date, truncated, clean=None):
    """A parsed record in the shape monthly_delivery expects, with alert provenance.

    `clean` is the run's redactor: no feed address survives as a link or inside a text
    field. Text that may be abstract text is kept out of the journal, which is published."""
    clean = clean or redactor()
    authors = [clean(a) for a in as_authors(record.get('authors'))]
    url = str(record.get('source_url') or '')
    if not url.startswith('https://') or clean(url) != url or SUMMARY_LINK.search(url):
        url = ''                                           # never a feed address, a result list or plain http
    journal, abstract = clean(str(record.get('journal') or '')), clean(str(record.get('abstract') or ''))
    if snippet_like(journal):
        journal, abstract = '', ' '.join(part for part in (journal, abstract) if part)
    source = dict(database=alert['chapter_database'], strategy=alert['strategy'],
                  search=f'monthly-alert-{alert["database"]}-{alert["strategy"]}-{batch[:12]}',
                  file=f'alerts/{alert["database"]}/{batch[:12]}', date=date,
                  # The record within its batch: the database's accession, else the feed item's own
                  # key (a feed may reorder its items between two reads), else the position.
                  record=str(record.get('accession') or (_digest(record['guid'])[:16] if record.get('guid') else position)),
                  alert_name=alert['name'], truncated=bool(truncated))
    if url:
        source['source_url'] = url
    staged = dict(chapter=alert['chapter'], title=clean(' '.join(str(record.get('title') or '').split())), authors=authors,
                  first_author=family_name(authors[0]) if authors else '', year=record.get('year'), doi=clean_doi(record.get('doi')),
                  pmid=clean_pmid(record.get('pmid')), journal=journal, abstract=abstract, sources=[source])
    if staged['abstract']:
        staged['abstract_source'] = 'alert:' + alert['database']
    if is_truncated(dict(record, abstract=abstract)):
        staged['abstract_truncated'] = True
    if record.get('accession'):
        staged['accession'] = str(record['accession'])
        staged['accession_database'] = alert['database']
        staged['accessions'] = sorted(accession_keys(staged))
    return staged


def outside_window(record, alert):
    """Only a known year before the chapter's first eligible year is set aside."""
    floor = S.year_window(alert.get('years'))[0]
    return bool(floor and record.get('year') and int(record['year']) < floor)


def fetch(url, limit=4 * 1024 * 1024):
    parts = U.urlsplit(url)
    if parts.scheme != 'https' or not parts.hostname:
        raise ValueError('Only https addresses are fetched')
    request = H.Request(url, headers={'User-Agent': USER_AGENT, 'Accept': 'application/json, application/xml, text/xml, */*'})
    with H.urlopen(request, timeout=40) as response:
        content = response.read(limit + 1)
    if len(content) > limit:
        raise ValueError('Response exceeds size limit')
    return content


def _title_words(title):
    return ' '.join(re.findall(r'\w+', str(title or '')))[:300]


def europe_pmc(record, get):
    query = f'DOI:"{record["doi"]}"' if record.get('doi') else f'TITLE:"{_title_words(record["title"])}"'
    url = 'https://www.ebi.ac.uk/europepmc/webservices/rest/search?' + U.urlencode({'query': query, 'format': 'json', 'resultType': 'core', 'pageSize': 10})
    for r in json.loads(get(url)).get('resultList', {}).get('result', []):
        journal = (r.get('journalInfo') or {}).get('journal') or {}
        yield dict(doi=r.get('doi'), pmid=r.get('pmid') or (r.get('id') if r.get('source') == 'MED' else ''), title=r.get('title'),
                   journals=[journal.get('title'), journal.get('medlineAbbreviation'), journal.get('isoabbreviation'), r.get('journalTitle')],
                   year=r.get('pubYear'), authors=[a.get('fullName') for a in (r.get('authorList') or {}).get('author', []) if a.get('fullName')],
                   abstract=re.sub(r'<[^>]+>', '', r.get('abstractText') or ''))


def pubmed(record, get):
    import screen
    term = f'{record["doi"]}[doi]' if record.get('doi') else f'{_title_words(record["title"])}[Title]'
    base = 'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/'
    ids = json.loads(get(base + 'esearch.fcgi?' + U.urlencode({'db': 'pubmed', 'term': term, 'retmax': 10, 'retmode': 'json', 'tool': 'stroke-kb'})))
    ids = (ids.get('esearchresult') or {}).get('idlist') or []
    if not ids:
        return
    for r in screen.parse_pubmed_xml(get(base + 'efetch.fcgi?' + U.urlencode({'db': 'pubmed', 'id': ','.join(ids), 'retmode': 'xml', 'tool': 'stroke-kb'}))):
        yield dict(doi=r.get('doi'), pmid=r.get('pmid'), title=r.get('title'), journals=[r.get('journal')], year=r.get('year'),
                   authors=r.get('authors') or [], abstract=r.get('abstract') or '')


def crossref(record, get):
    if record.get('doi'):
        items = [json.loads(get('https://api.crossref.org/works/' + U.quote(record['doi'], safe='/'))).get('message') or {}]
    else:
        items = (json.loads(get('https://api.crossref.org/works?' + U.urlencode({'query.bibliographic': _title_words(record['title']), 'rows': 10}))).get('message') or {}).get('items') or []
    for r in items:
        date = ((r.get('issued') or {}).get('date-parts') or [[None]])[0]
        yield dict(doi=r.get('DOI'), pmid='', title=' '.join(r.get('title') or []), journals=(r.get('container-title') or []) + (r.get('short-container-title') or []),
                   year=date[0] if date else None, authors=[', '.join(x for x in (a.get('family'), a.get('given')) if x) for a in r.get('author') or [] if a.get('family')],
                   abstract=' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', r.get('abstract') or '')).split()))


def openalex(record, get):
    if record.get('doi'):
        items = [json.loads(get('https://api.openalex.org/works/https://doi.org/' + U.quote(record['doi'], safe='/')))]
    else:
        items = json.loads(get('https://api.openalex.org/works?' + U.urlencode({'filter': 'title.search:' + re.sub(r'[,:|]', ' ', _title_words(record['title'])), 'per-page': 10}))).get('results') or []
    for r in items:
        words = sorted((position, word) for word, positions in (r.get('abstract_inverted_index') or {}).items() for position in positions)
        source = ((r.get('primary_location') or {}).get('source') or {})
        yield dict(doi=r.get('doi'), pmid=str((r.get('ids') or {}).get('pmid') or '').rsplit('/', 1)[-1], title=r.get('title') or r.get('display_name'),
                   journals=[source.get('display_name'), *(source.get('alternate_titles') or [])], year=r.get('publication_year'),
                   authors=[(a.get('author') or {}).get('display_name') for a in r.get('authorships') or [] if (a.get('author') or {}).get('display_name')],
                   abstract=' '.join(word for _, word in words))


PROVIDERS = (('europe_pmc', europe_pmc), ('pubmed', pubmed), ('crossref', crossref), ('openalex', openalex))


def _same_work(record, found):
    """Exact DOI when the alert gave one; otherwise title, journal and (if known) year."""
    if record.get('doi'):
        return clean_doi(found.get('doi')) == record['doi']
    title, journal = S.norm_title(record.get('title')), norm_journal(record.get('journal'))
    if len(title) < 20 or not journal or S.norm_title(found.get('title')) != title:
        return False
    if journal not in {norm_journal(j) for j in found.get('journals') or [] if j}:
        return False
    return not record.get('year') or str(found.get('year') or '') == str(record['year'])


def _clash(a, b):
    """Two sets of identifiers that cannot belong to one paper."""
    return any(a.get(key) and b.get(key) and a[key] != b[key] for key in ('doi', 'pmid'))


def _whole(text):
    text = ' '.join(str(text or '').split())
    return bool(text) and not text.endswith(ELLIPSIS)


def enrich(record, get=fetch, providers=PROVIDERS, pause=0.0):
    """Fill missing identifiers and an empty or cut-off abstract from open indexes.

    Identity is settled before anything is copied. A provider result whose DOI or PMID
    disagrees with the alert's, or with another provider's, contributes nothing at all (no
    abstract, authors, year or journal) and the record is flagged for a person. Vendor
    identifiers are never overwritten. Without a DOI, one provider's single exact match is
    used only while every other matching provider agrees on the identifiers."""
    vendor = dict(doi=clean_doi(record.get('doi')), pmid=clean_pmid(record.get('pmid')))
    had_doi, gathered, errors = bool(vendor['doi']), [], []
    for name, provider in providers:
        sound = [g for g in gathered if not g['split'] and not _clash(g, vendor)]
        if had_doi and (vendor['pmid'] or any(g['pmid'] for g in sound)) and \
                ((record.get('abstract') and not is_truncated(record)) or any(_whole(g['abstract']) for g in sound)):
            break                                                  # without a DOI every provider is asked, so disagreement shows
        try:
            matches = [f for f in provider(record, get) if _same_work(record, f)]
        except Exception as exc:                                   # noqa: BLE001 - a provider outage is not fatal
            errors.append(f'{name}: {type(exc).__name__}')
            continue
        finally:
            if pause: time.sleep(pause)
        if not matches:
            continue
        dois = {clean_doi(m.get('doi')) for m in matches} - {''}
        pmids = {clean_pmid(m.get('pmid')) for m in matches} - {''}
        if not had_doi and (len(dois) > 1 or len(pmids) > 1):
            return dict(record, enrichment='ambiguous')            # several different papers share title and journal
        found = dict(matches[0], provider=name, doi=next(iter(dois), ''), pmid=next(iter(pmids)) if len(pmids) == 1 else '',
                     split=len(pmids) > 1, abstract=max((str(m.get('abstract') or '') for m in matches), key=len))
        if not had_doi and any(found['doi'] and g['doi'] and found['doi'] != g['doi'] for g in gathered):
            return dict(record, enrichment='ambiguous')
        gathered.append(found)
    # Identity first: which results disagree with the vendor's identifiers, or (among those
    # that do not) with each other?
    conflicting = [g for g in gathered if g['split'] or _clash(g, vendor)]
    rest = [g for g in gathered if not any(g is c for c in conflicting)]
    conflicting += [g for g in rest if any(_clash(g, other) for other in rest if other is not g)]
    result = dict(record)
    for found in gathered:
        if any(found is g for g in conflicting):
            continue                                               # nothing is copied from a result that may be another paper
        for key in ('doi', 'pmid'):
            if found[key] and not result.get(key) and not conflicting:
                result[key] = found[key]
                result.setdefault('identifier_source', found['provider'])
        text = ' '.join(str(found.get('abstract') or '').split())
        if _whole(text) and (not result.get('abstract') or is_truncated(result)):
            result['abstract'], result['abstract_source'] = text, found['provider']
            result.pop('abstract_truncated', None)
        if not result.get('year') and clean_year(found.get('year')):
            result['year'] = clean_year(found['year'])
        if not result.get('authors') and found.get('authors'):
            result['authors'] = as_authors(found['authors'])
            result['first_author'] = family_name(result['authors'][0])
        if not result.get('journal') and found.get('journals'):
            result['journal'] = next((j for j in found['journals'] if j), '')
    if conflicting:
        result['identifier_conflict'] = True                       # the vendor's identifiers stand; a person decides
    if gathered:
        result['enrichment'] = '+'.join(g['provider'] for g in gathered)
    if errors:
        result['enrichment_errors'] = errors
    return result


# ----------------------------------------------------------------------------
# Private storage (R2). `store` needs call/get/put/delete/keys, as collect_open_access.R2.
# ----------------------------------------------------------------------------

def storage():
    from collect_open_access import R2
    account = ROOT / 'deployment/open-access.json'
    if 'CLOUDFLARE_ACCOUNT_ID' not in os.environ and account.exists():
        os.environ['CLOUDFLARE_ACCOUNT_ID'] = json.loads(account.read_text())['account_id']
    return R2(BUCKET)


def get_bytes(store, key):
    return store.call('GET', key)


def put_bytes(store, key, data, content_type='application/octet-stream'):
    store.call('PUT', key, data, content_type=content_type)


def move(store, source, target, raw_suffixes):
    """Copy the envelope and its raw file, then delete the originals (copy first: never lose mail)."""
    envelope = store.get(source + '.json')
    for suffix in raw_suffixes:
        raw = get_bytes(store, source + suffix)
        if raw is not None:
            put_bytes(store, target + suffix, raw)
    if envelope is not None:
        store.put(target + '.json', envelope)
    for suffix in (*raw_suffixes, '.json'):
        store.delete(source + suffix)


def feed_addresses(store, environ=os.environ):
    """{alert id: private feed address} from the private bucket and/or the ALERT_RSS_FEEDS secret."""
    feeds = dict(store.get(FEEDS, {}) or {})
    if environ.get('ALERT_RSS_FEEDS'):
        feeds.update(json.loads(environ['ALERT_RSS_FEEDS']))
    return feeds


def fetch_feed(url):
    host = (U.urlsplit(url).hostname or '').lower()
    if not any(host == h or host.endswith('.' + h) for h in FEED_HOSTS):
        raise ValueError('Feed host is not an EBSCO address')
    return fetch(url)


def _digest(text):
    return hashlib.sha256(str(text).encode()).hexdigest()


# Parsing faults quarantine one message; storage faults (RuntimeError) stop the run for a retry.
UNREADABLE = (ValueError, LookupError, TypeError, AttributeError, ET.ParseError, csv.Error)


def _received(envelope):
    """Sort key for the inbox: when an item was received; an unreadable time goes last."""
    try:
        moment = dt.datetime.fromisoformat(str(envelope.get('received_at')).replace('Z', '+00:00'))
        return 0, moment.astimezone(dt.timezone.utc).isoformat()
    except (ValueError, TypeError):
        return 1, ''


def content_key(message):
    """Identity of an alert by what it says: subject, text and attachments. Transport headers
    (Received lines, forwarding wrappers) differ between routes and are left out, so the same
    alert is recognised without a Message-ID and after a forward that gave it a new one."""
    digest = hashlib.sha256(re.sub(r'^(?:\s*(?:fw|fwd|re)\s*:\s*)+', '', ' '.join(str(message.get('subject') or '').split()), flags=re.I).casefold().encode())
    for part in message.get('texts') or []:
        digest.update(b'\0' + ' '.join(str(part).split()).encode())
    for attachment in sorted(hashlib.sha256(raw).hexdigest() for _, raw in message.get('attachments') or []):
        digest.update(b'\0' + attachment.encode())
    return 'content:' + digest.hexdigest()


def collect(output, store=None, registry=None, get=fetch, feed_get=fetch_feed, environ=os.environ, enrich_seconds=600, pause=0.15):
    """Stage every pending alert, oldest first. Inbox objects are read, never moved: `archive`
    does that after the delivery commit has been pushed."""
    store = store or storage()
    registry = load_registry() if registry is None else registry
    output.mkdir(parents=True, exist_ok=True)
    ledger = store.get(LEDGER, {}) or {}
    done_messages, feed_state = ledger.get('messages', {}), ledger.get('feeds', {})
    feeds = feed_addresses(store, environ)
    clean = redactor(feeds.values())                       # nothing written below may carry a feed address
    candidates, report, items, seen_now, batches = [], [], [], set(), []
    stamp = now()

    def admit(alert, batch, date, parsed, expected, truncated, via, **extra):
        rows = [stage(r, alert, batch, i, date, truncated, clean) for i, r in enumerate(parsed, 1)]
        batches.append(dict(alert=alert, batch=batch, date=date, rows=rows, expected=expected, truncated=truncated, via=via, extra=extra))

    inbox = []
    for key in store.keys(INBOX):
        if key.endswith('.json'):
            envelope = store.get(key) or {}
            inbox.append((_received(envelope), key, envelope))
    # Chronological, not the bucket's hash order: the first copy of an alert is the one
    # delivered, and coverage reads the newest result of each alert by its date.
    for _, key, envelope in sorted(inbox, key=lambda entry: entry[:2]):
        inbox_id = str(envelope.get('id') or Path(key).stem)
        item = dict(id=inbox_id, kind=envelope.get('kind') or 'email', disposition='archive')
        items.append(item)
        try:
            if item['kind'] == 'export':
                raw = get_bytes(store, INBOX + inbox_id + '.export')
                if raw is None:
                    raise ValueError('export file missing')
                alert, reason = map_alert(registry, None, '', pinned=envelope.get('alert_id'))
                message_key = 'export:' + inbox_id
                keys = [message_key]
                if message_key in done_messages:
                    item.update(duplicate=True, reason='export already delivered')
                    continue
                if not alert:
                    item.update(disposition='quarantine', reason=reason)
                    continue
                parsed, total, partial = parse_export(raw, envelope.get('filename'), envelope.get('format'))
                rejected = total - len(parsed)
                expected = envelope.get('expected_total') or total
                truncated = bool(partial or (expected and len(parsed) < expected))
                via, extra = 'export', ({'rejected_rows': rejected} if rejected else {})
            else:
                raw = get_bytes(store, INBOX + inbox_id + '.eml')
                if raw is None:
                    raise ValueError('message file missing')
                message = read_message(raw)
                content = content_key(message)
                # No Message-ID: the alert's own content identifies it, never the raw bytes,
                # whose Received headers differ for every route.
                message_key = message['message_id'] or envelope.get('message_id') or content
                keys = [message_key, content]
                if any(k in done_messages or k in seen_now for k in keys):
                    item.update(disposition='archive', duplicate=True, reason='message already processed')
                    continue
                text = '\n'.join([message['subject'], *message['texts']])
                platform = platform_of(message['sender'], text)
                alert, reason = map_alert(registry, platform, text, pinned=envelope.get('alert_id'))
                notice = administrative_notice(message, platform)
                if notice:
                    # About an alert, not from it: filed and remembered, with no search record,
                    # whether or not it names exactly one saved alert.
                    seen_now.update(keys)
                    item.update(disposition='archive', administrative=True, message_key=message_key, content_key=content, reason=notice)
                    if alert:
                        item['alert'] = alert['id']
                    continue
                if not alert:
                    item.update(disposition='quarantine', reason=reason)
                    continue
                parsed, expected, truncated = parse_email(alert['platform'], message)
                via, extra = ('forward' if message['forwarded'] else 'email'), {}
                item['content_key'] = content
            seen_now.update(keys)
            item.update(alert=alert['id'], message_key=message_key, records=len(parsed), truncated=bool(truncated), **extra)
            admit(alert, inbox_id, str(envelope.get('received_at') or stamp), parsed, expected, truncated, via, **extra)
        except UNREADABLE as exc:                                   # one bad message must not block the rest
            item.update(disposition='quarantine', reason=f'unreadable: {type(exc).__name__}')

    by_id = {a['id']: a for a in registry}
    for alert_id, url in sorted(feeds.items()):
        alert = by_id.get(alert_id)
        entry = dict(id='rss:' + alert_id, kind='rss', alert=alert_id, disposition='none')
        try:
            if not alert or alert['status'] != 'active' or 'rss' not in alert.get('delivery', []):
                raise LookupError('feed is not tied to an active saved alert with RSS delivery')
            raw = feed_get(url)
            # The feed says which alert it is. A draft alert, another alert or conflicting
            # signals refuse it, whatever feeds.json ties the address to.
            refusal = feed_refusal(registry, alert, rss_channel_text(raw))
            if refusal:
                raise LookupError(refusal)
            parsed, expected, truncated = parse_rss(raw)
            known = set((feed_state.get(alert_id) or {}).get('seen', []))
            fresh = [r for r in parsed if _digest(r['guid']) not in known]
            if not fresh:
                continue                                            # placeholder or nothing new: no search record
            batch = _digest(alert_id + '|' + '|'.join(sorted(_digest(r['guid']) for r in fresh)))[:32]
            put_bytes(store, f'{PREFIX}rss/{batch}.xml', raw, 'application/rss+xml')
            entry.update(disposition='feed', batch=batch, records=len(fresh), seen=[_digest(r['guid']) for r in fresh])
            items.append(entry)
            admit(alert, batch, stamp, fresh, expected, truncated, 'rss')
        except Exception as exc:                                    # noqa: BLE001 - never print the address
            entry.update(disposition='failed', reason=str(exc) if isinstance(exc, LookupError) else f'feed unavailable: {type(exc).__name__}')
            items.append(entry)

    def search_row(alert, batch, date, parsed, kept, expected, truncated, via, **extra):
        return dict(chapter=alert['chapter'], database=alert['database'], chapter_database=alert['chapter_database'], strategy=alert['strategy'],
                    alert_id=alert['id'], alert_name=alert['name'], query=alert['query'], date=date, via=via, batch=batch[:12],
                    id=f'monthly-alert-{alert["database"]}-{alert["strategy"]}-{batch[:12]}',
                    status='partial' if truncated else 'complete', truncated=bool(truncated), hits=expected, retrieved=parsed,
                    new_unique=kept, outside_window=parsed - kept, **extra)

    # Enrichment comes before the publication window: a title-only record whose year an open
    # index supplies (1995 for a chapter that starts in 2000) is set aside and counted.
    deadline = time.monotonic() + enrich_seconds
    for entry in batches:
        rows = entry['rows']
        for index, row in enumerate(rows):
            if time.monotonic() > deadline:
                row['enrichment'] = 'skipped'
            else:
                rows[index] = enrich(row, get, pause=pause)
        kept = [r for r in rows if not outside_window(r, entry['alert'])]
        candidates.extend(kept)
        report.append(search_row(entry['alert'], entry['batch'], entry['date'], len(rows), len(kept), entry['expected'], entry['truncated'],
                                 entry['via'], **entry['extra']))

    quarantined = [i for i in items if i['disposition'] == 'quarantine']
    failed = [i for i in items if i['disposition'] == 'failed']
    administrative = [i for i in items if i.get('administrative')]
    summary = dict(collected_at=stamp, pending=len(items), processed=len(report), records=len(candidates),
                   quarantined=len(quarantined), failed=len(failed), administrative=len(administrative), truncated=sorted({r['alert_id'] for r in report if r['truncated']}),
                   searches=report, items=items)
    lines = [f'Saved alerts: {len(report)} delivered, {len(candidates)} records staged, {len(quarantined)} quarantined, {len(failed)} feeds failed'
             + (f', {len(administrative)} administrative' if administrative else '') + '.']
    lines += [f'- {r["chapter"]} / {r["database"]} / {r["strategy"]}: {r["status"]} ({r["retrieved"]} records'
              + (f', {r["rejected_rows"]} rows rejected' if r.get('rejected_rows') else '') + ')' for r in report]
    lines += [f'- quarantined {i["id"][:12]}: {i["reason"]}' for i in quarantined] + [f'- {i["alert"]}: {i["reason"]}' for i in failed]
    lines += [f'- administrative {i["id"][:12]}: {i["reason"]}; filed without a search record' for i in administrative]
    candidates, summary, lines = withhold(candidates, clean), withhold(summary, clean), withhold(lines, clean)
    (output / 'alert-candidates.json').write_text(json.dumps(candidates, ensure_ascii=False, indent=2) + '\n')
    (output / 'alerts-report.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n')
    (output / 'alerts-summary.txt').write_text('\n'.join(lines) + '\n')
    print('\n'.join(lines))
    if environ.get('GITHUB_OUTPUT'):
        with open(environ['GITHUB_OUTPUT'], 'a') as handle:
            handle.write(f'pending={len(items)}\n')
    return summary


def archive(output, store=None, run_id=''):
    """File what `collect` staged. Run only after the delivery commit was pushed."""
    store = store or storage()
    summary = json.loads((output / 'alerts-report.json').read_text())
    ledger = store.get(LEDGER, {}) or {}
    messages, feeds = ledger.setdefault('messages', {}), ledger.setdefault('feeds', {})
    moved, pending_deletes = 0, []
    for item in summary['items']:
        if item['disposition'] == 'feed':
            state = feeds.setdefault(item['alert'], {'seen': []})
            state['seen'] = (state['seen'] + [g for g in item['seen'] if g not in state['seen']])[-20000:]
            state['last_delivery'] = summary['collected_at']
        elif item['disposition'] in ('archive', 'quarantine'):
            raw = ('.export',) if item['kind'] == 'export' else ('.eml',)
            source, target = INBOX + item['id'], (QUARANTINE if item['disposition'] == 'quarantine' else ARCHIVE) + item['id']
            envelope = store.get(source + '.json')
            for suffix in raw:
                body = get_bytes(store, source + suffix)
                if body is not None:
                    put_bytes(store, target + suffix, body)
            if envelope is not None:
                if item['disposition'] == 'quarantine':
                    envelope = dict(envelope, quarantine_reason=item.get('reason'), quarantined_at=now())
                store.put(target + '.json', envelope)
            pending_deletes.extend(source + suffix for suffix in (*raw, '.json'))
            moved += 1
            if item.get('message_key') and item['disposition'] == 'archive':
                filed = dict(inbox_id=item['id'], alert=item.get('alert'), run=str(run_id), processed_at=now())
                for key in dict.fromkeys(k for k in (item['message_key'], item.get('content_key')) if k):
                    messages[key] = filed
    ledger['updated'] = now()
    # Persist the ledger before removing inbox objects so a ledger write failure leaves them recoverable.
    store.put(LEDGER, ledger)
    for key in pending_deletes:
        store.delete(key)
    print(f'{moved} messages filed; ledger updated.')
    return moved


def import_export(alert_id, path, store=None, registry=None, expected_total=None, dry_run=False):
    """Upload one export for a saved alert; the next collect delivers it. A file with no
    usable record is refused here; one with rejected rows is delivered as partial."""
    registry = load_registry() if registry is None else registry
    alert, reason = map_alert(registry, None, '', pinned=alert_id)
    if not alert:
        raise SystemExit(f'Cannot import: {reason}. Only active saved alerts are imported.')
    raw = Path(path).read_bytes()
    fmt = export_format(Path(path).name, raw)
    try:
        rows, total, partial = parse_export(raw, Path(path).name, fmt)
    except UNREADABLE as exc:
        raise SystemExit(f'Cannot import {Path(path).name}: {exc}') from None
    # The alert is part of the key: the same file uploaded for two alerts is two deliveries.
    digest = hashlib.sha256(alert['id'].encode() + b':' + raw).hexdigest()
    print(f'{alert["id"]}: {len(rows)} records in {Path(path).name}' + (f' (expected {expected_total})' if expected_total else ''))
    if partial:
        print(f'{total - len(rows)} rows could not be read (no title, or outside a record): this export will be delivered as partial.')
    if dry_run:
        return digest[:32]
    store = store or storage()
    put_bytes(store, INBOX + digest[:32] + '.export', raw)
    store.put(INBOX + digest[:32] + '.json', dict(id=digest[:32], raw_sha256=hashlib.sha256(raw).hexdigest(), kind='export', format=fmt,
                                                  alert_id=alert['id'], filename=Path(path).name, trust='manual', received_at=now(),
                                                  size=len(raw), expected_total=expected_total))
    print('Uploaded to the private inbox; the next monthly-search run delivers it.')
    return digest[:32]


def release(inbox_id, store=None, alert_id=None):
    """Return a quarantined message to the inbox once a person has checked it."""
    store = store or storage()
    envelope = store.get(QUARANTINE + inbox_id + '.json')
    if envelope is None:
        raise SystemExit(f'No quarantined message {inbox_id}')
    released = dict(envelope, trust='released', released_at=now())
    released.pop('quarantine_reason', None)
    if alert_id:
        released['alert_id'] = alert_id
    store.put(QUARANTINE + inbox_id + '.json', released)
    move(store, QUARANTINE + inbox_id, INBOX + inbox_id, ('.export',) if envelope.get('kind') == 'export' else ('.eml',))
    print(f'{inbox_id}: released to the inbox' + (f' for {alert_id}' if alert_id else ''))


STATUS_FIELDS = ('id', 'kind', 'received_at', 'header_from', 'trust', 'auth', 'subject', 'alert_id', 'filename',
                 'quarantine_reason', 'quarantined_at', 'released_at')


def status_report(store=None, recent=10):
    """Read-only state of the private alert storage, safe to print.

    Only envelopes (.json), the ledger and the *names* of the configured feeds are read: never a
    raw message or export, a feed address, an abstract or a credential. Every string is passed
    through the feed redactor as well, in case an envelope field quotes an address."""
    store = store or storage()
    feeds = store.get(FEEDS, {}) or {}
    clean = redactor(feeds.values() if isinstance(feeds, dict) else ())
    ledger = store.get(LEDGER, {}) or {}
    messages, feed_state = ledger.get('messages') or {}, ledger.get('feeds') or {}
    filed = {}                                             # inbox id -> its ledger entry (two keys may share one)
    for entry in messages.values():
        if isinstance(entry, dict) and entry.get('inbox_id'):
            filed.setdefault(str(entry['inbox_id']), entry)

    def folder(prefix, limit=None):
        keys = sorted(k for k in store.keys(prefix) if k.endswith('.json'))
        chosen = keys
        if limit is not None:
            # Only the envelopes that will be shown are fetched: the archive keeps growing. The
            # ledger says which were filed last; a message it does not list (a filed duplicate)
            # fills any remaining place.
            order = sorted(filed, key=lambda inbox_id: str(filed[inbox_id].get('processed_at') or ''), reverse=True)
            wanted = [k for k in (prefix + inbox_id + '.json' for inbox_id in order) if k in set(keys)]
            chosen = (wanted + [k for k in keys if k not in set(wanted)])[:limit]
        rows = []
        for key in chosen:
            envelope = store.get(key) or {}
            row = {field: envelope[field] for field in STATUS_FIELDS if envelope.get(field) not in (None, '')}
            row.setdefault('id', Path(key).stem)
            entry = filed.get(str(row['id']))
            if prefix == ARCHIVE and entry:
                row.update({k: entry[k] for k in ('alert', 'run', 'processed_at') if entry.get(k)})
            rows.append((_received(envelope), row))
        return len(keys), [row for _, row in sorted(rows, key=lambda pair: (pair[0], pair[1]['id']))]

    inbox_count, inbox = folder(INBOX)
    quarantine_count, quarantine = folder(QUARANTINE)
    archive_count, archived = folder(ARCHIVE, max(int(recent or 0), 0))
    names = sorted(str(name) for name in feeds) if isinstance(feeds, dict) else []
    report = dict(checked_at=now(), inbox=dict(count=inbox_count, items=inbox), quarantine=dict(count=quarantine_count, items=quarantine),
                  archive=dict(count=archive_count, recent=archived),
                  ledger=dict(messages=len(messages), updated=ledger.get('updated')),
                  feeds=dict(configured=names, deliveries={name: {'last_delivery': state.get('last_delivery'), 'seen': len(state.get('seen') or [])}
                                                           for name, state in sorted(feed_state.items()) if isinstance(state, dict)}))
    return withhold(report, clean)


def status_lines(report, registry=None):
    """The status report as text. `registry` adds each feed's saved-alert status."""
    by_id = {a['id']: a for a in registry or []}

    def describe(row):
        sender = row.get('header_from') or row.get('filename') or row.get('kind') or ''
        parts = [f'- {row["id"]}', str(row.get('received_at') or 'no received time'), f'from {sender}' if sender else '',
                 f'trust={row["trust"]}' if row.get('trust') else '', f'auth={json.dumps(row["auth"], ensure_ascii=False, sort_keys=True)}' if row.get('auth') else '',
                 f'alert={row.get("alert") or row.get("alert_id")}' if row.get('alert') or row.get('alert_id') else '',
                 f'run={row["run"]}' if row.get('run') else '', f'subject: {row["subject"]}' if row.get('subject') else '',
                 f'quarantine reason: {row["quarantine_reason"]}' if row.get('quarantine_reason') else '']
        return ' | '.join(' '.join(str(p).split()) for p in parts if p)

    lines = [f'Saved-alert storage at {report["checked_at"]}',
             f'inbox: {report["inbox"]["count"]} | quarantine: {report["quarantine"]["count"]} | archive: {report["archive"]["count"]} | '
             f'ledger messages: {report["ledger"]["messages"]} (updated {report["ledger"].get("updated") or "never"})']
    feeds = report['feeds']
    lines.append(f'configured RSS feeds ({len(feeds["configured"])}): {feeds["configured"]}')
    for name in sorted(set(feeds['configured']) | set(feeds['deliveries'])):
        state = feeds['deliveries'].get(name) or {}
        alert = by_id.get(name)
        lines.append(f'- {name}: ' + ('configured' if name in feeds['configured'] else 'not configured')
                     + (f', alert {alert["status"]}' if alert else (', not in the registry' if registry else ''))
                     + f', last delivery {state.get("last_delivery") or "none"}, {state.get("seen", 0)} records seen')
    for title, rows in (('Inbox', report['inbox']['items']), ('Quarantine', report['quarantine']['items']),
                        (f'Archive, most recent {len(report["archive"]["recent"])}', report['archive']['recent'])):
        lines.append(f'{title}:' + ('' if rows else ' none'))
        lines += [describe(row) for row in rows]
    return lines


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--wrangler', help='Path to a signed-in Wrangler (local use; CI uses CLOUDFLARE_API_TOKEN)')
    commands = parser.add_subparsers(dest='command', required=True)
    c = commands.add_parser('collect'); c.add_argument('--output', type=Path, required=True); c.add_argument('--enrich-minutes', type=float, default=10)
    a = commands.add_parser('archive'); a.add_argument('--output', type=Path, required=True); a.add_argument('--run-id', default='')
    i = commands.add_parser('import'); i.add_argument('--alert', required=True); i.add_argument('--file', type=Path, required=True)
    i.add_argument('--expected-total', type=int); i.add_argument('--dry-run', action='store_true')
    r = commands.add_parser('release'); r.add_argument('id'); r.add_argument('--alert')
    s = commands.add_parser('status', help='read-only counts and message metadata; never prints a feed address or a message body')
    s.add_argument('--recent', type=int, default=10, help='how many of the newest archived messages to list')
    v = commands.add_parser('coverage', help='audit common-core database coverage of every chapter')
    v.add_argument('--strict', action='store_true', help='exit 1 when any core database is not searched')
    v.add_argument('--publish', action='store_true', help='refresh the registry copy and audit in explorer/monthly-search.json')
    args = parser.parse_args(argv)
    if args.wrangler:
        os.environ['STROKE_KB_WRANGLER'] = args.wrangler
    if args.command == 'coverage':
        audit, text = coverage_report(publish=args.publish)
        print(text)
        return int(args.strict and not all(part['complete'] for part in audit['chapters'].values()))
    if args.command == 'status':
        print('\n'.join(status_lines(status_report(recent=args.recent), load_registry())))
        return 0
    if args.command == 'collect':
        collect(args.output, enrich_seconds=args.enrich_minutes * 60)
    elif args.command == 'archive':
        archive(args.output, run_id=args.run_id)
    elif args.command == 'import':
        import_export(args.alert, args.file, expected_total=args.expected_total, dry_run=args.dry_run)
    else:
        release(args.id, alert_id=args.alert)
    return 0


if __name__ == '__main__':
    sys.exit(main())
