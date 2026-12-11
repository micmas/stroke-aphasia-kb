#!/usr/bin/env python3
"""Saved-alert ingestion for monthly reference discovery.

Reads alert emails captured by the inbound mail Worker, private EBSCOhost RSS feeds
and manually uploaded RIS/NBIB/CSV exports, and stages their records for
`monthly_delivery.py`. Nothing here makes a screening decision.

    collect  read the private inbox and feeds; write staged records and a report
    archive  after delivery was pushed: file the processed messages, update the ledger
    import   upload a complete export for one saved alert (picked up by the next collect)
    release  move a quarantined message back to the inbox after a person checked it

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


def surname_keys(record):
    """Every plausible normalised family name of a record's first author.

    Registers disagree about the form: screen.py keeps the first word ('van' of
    'van der Berg A'), exports keep 'Surname, Given', OpenAlex keeps 'Given Surname'."""
    keys = set()
    first = str(record.get('first_author') or '').strip()
    if first:
        keys.add(norm(first))
        keys.add(surname(first))
    authors = as_authors(record.get('authors'))
    if authors:
        family, sure = _name_parts(authors[0])
        keys.add(norm(''.join(family)))
        if family:
            keys.add(norm(family[0]))
        if not sure:
            tokens = authors[0].split()
            keys.update({norm(tokens[0]), norm(tokens[-1])})
    return {k for k in keys if k}


def surnames_agree(a, b):
    ka, kb = surname_keys(a), surname_keys(b)
    if not ka or not kb:
        return None                                   # unknown on one side: not a conflict
    return bool(ka & kb) or any(x.startswith(y) or y.startswith(x) for x in ka for y in kb if min(len(x), len(y)) >= 3)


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


def map_alert(alerts, platform, text, pinned=None):
    """(alert, reason). Exactly one active registry entry or quarantine: query text first
    (within the implied platform), then alert name or alias. Conflicting signals quarantine."""
    by_id = {a['id']: a for a in alerts}
    if pinned:
        alert = by_id.get(pinned)
        if not alert:
            return None, f'unknown alert id {pinned}'
        return (alert, None) if alert['status'] == 'active' else (None, f'alert {pinned} is {alert["status"]}')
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
        both = [a for a in by_query if a in by_name]
        chosen = both if both else []
        if not both:
            return None, 'query text and alert name point to different saved alerts'
    else:
        chosen = by_query or by_name
    if not chosen:
        return None, 'no saved alert matches this message'
    if len(chosen) > 1:
        return None, 'ambiguous: ' + ', '.join(sorted(a['id'] for a in chosen))
    alert = chosen[0]
    if alert['status'] != 'active':
        return None, f'alert {alert["id"]} is {alert["status"]}'
    return alert, None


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


def read_message(raw):
    """The alert inside a captured message: unwraps attached and inline (Outlook) forwards."""
    outer = email.message_from_bytes(raw, policy=email.policy.default)
    message, forwarded = outer, False
    for part in outer.walk():
        inner = None
        if part.get_content_type() == 'message/rfc822':
            payload = part.get_payload()
            inner = payload[0] if isinstance(payload, list) and payload else None
        elif str(part.get_filename() or '').lower().endswith('.eml'):
            inner = email.message_from_bytes(part.get_payload(decode=True) or b'', policy=email.policy.default)
        if inner is not None:
            message, forwarded = inner, True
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
    missing = [k for k in order if k not in fields]
    for index, key in enumerate(missing):
        if not loose:
            break
        fields[key] = ' '.join(loose) if index == len(missing) - 1 else loose.pop(0)
        if index == len(missing) - 1:
            loose = []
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
    link = fields.get('link') or next(iter(urls), '')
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


def parse_wos(text):
    """Web of Science saved-search alert: 'has N new record(s)', 'Showing X of the Y', then
    one block per record (title, journal, snippet)."""
    total = _number(re.search(r'\bhas\s+([\d,]+)\s+new\s+records?', text, re.I))
    showing = re.search(r'Showing\s+([\d,]+)\s+of\s+(?:the\s+)?([\d,]+)', text, re.I)
    shown, expected = _number(showing), total if total is not None else _number(showing, 2)
    anchor = showing or re.search(r'\bhas\s+[\d,]+\s+new\s+records?[^\n]*', text, re.I)
    if not anchor:
        return [], (0 if ZERO.search(text) else None), not ZERO.search(text)
    body = text[anchor.end():]
    body = body[body.find('\n') + 1:] if '\n' in body else ''
    blocks, kept = [], []
    for line in body.split('\n'):
        if FOOTER.match(line.strip()):
            break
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
    if merged and all(len(worded(b)) == 1 for b in merged) and shown and len(merged) in (2 * shown, 3 * shown):
        size = len(merged) // shown                       # one line per block: regroup by record
        merged = [sum(merged[i:i + size], []) for i in range(0, len(merged), size)]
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
    showing = re.search(r'Showing\s+([\d,]+)\s+of\s+(?:the\s+)?([\d,]+)', text, re.I)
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


def parse_export(raw, name='', fmt=None):
    """A complete RIS, NBIB or CSV export (attachment or manual upload)."""
    fmt = fmt or export_format(name, raw)
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        text = raw.decode('latin-1')
    rows = []
    if fmt in ('ris', 'nbib'):
        for tagged in tagged_records(text, fmt == 'nbib'):
            row = convert(tagged, fmt == 'nbib')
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
    else:
        raise ValueError('Unsupported export format; use RIS, NBIB or CSV')
    if any(not r['title'] for r in rows):
        raise ValueError('Export contains a record without a title')
    return rows, len(rows), False


def parse_email(platform, message):
    """Structured attachments are complete and win; else the best reading of the body."""
    best = ([], None, True)
    for name, raw in message['attachments']:
        fmt = export_format(name, raw)
        if fmt:
            rows, _, _ = parse_export(raw, name, fmt)
            if len(rows) > len(best[0]):
                best = (rows, len(rows), False)
    parser = EMAIL_PARSERS[platform]
    from_body = ([], None, True)
    for text in message['texts']:
        result = parser(text)
        if len(result[0]) > len(from_body[0]) or (not from_body[0] and from_body[1] is None):
            from_body = result
    if best[0]:
        expected = from_body[1] if from_body[1] is not None else best[1]
        return best[0], expected, bool(expected and len(best[0]) < expected)
    return from_body


def _local(tag):
    return tag.rsplit('}', 1)[-1].lower()


def rss_channel_title(raw):
    root = ET.fromstring(raw)
    channel = next((e for e in root.iter() if _local(e.tag) == 'channel'), root)
    return next((' '.join((e.text or '').split()) for e in channel if _local(e.tag) == 'title'), '')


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
    return bool(record.get('abstract_truncated')) or text.endswith(('...', '…'))


def stage(record, alert, batch, position, date, truncated):
    """A parsed record in the shape monthly_delivery expects, with alert provenance."""
    authors = as_authors(record.get('authors'))
    url = str(record.get('source_url') or '')
    if '/rss/' in url or not url.startswith('https://'):
        url = ''                                           # never a feed address, never plain http
    source = dict(database=alert['chapter_database'], strategy=alert['strategy'],
                  search=f'monthly-alert-{alert["database"]}-{alert["strategy"]}-{batch[:12]}',
                  file=f'alerts/{alert["database"]}/{batch[:12]}', record=str(record.get('accession') or position), date=date,
                  alert_name=alert['name'], truncated=bool(truncated))
    if url:
        source['source_url'] = url
    staged = dict(chapter=alert['chapter'], title=' '.join(str(record.get('title') or '').split()), authors=authors,
                  first_author=family_name(authors[0]) if authors else '', year=record.get('year'), doi=clean_doi(record.get('doi')),
                  pmid=clean_pmid(record.get('pmid')), journal=str(record.get('journal') or ''), abstract=str(record.get('abstract') or ''),
                  sources=[source])
    if staged['abstract']:
        staged['abstract_source'] = 'alert:' + alert['database']
    if is_truncated(record):
        staged['abstract_truncated'] = True
    if record.get('accession'):
        staged['accession'] = str(record['accession'])
        staged['accession_database'] = alert['database']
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


def enrich(record, get=fetch, providers=PROVIDERS, pause=0.0):
    """Fill missing identifiers and an empty or cut-off abstract from open indexes.

    Vendor identifiers are never overwritten. Without a DOI, one provider's single exact
    match is used only while every other matching provider agrees on the identifiers."""
    result, gathered, errors = dict(record), [], []
    had_doi = bool(record.get('doi'))
    for name, provider in providers:
        if had_doi and result.get('abstract') and not is_truncated(result) and result.get('pmid'):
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
        if len(pmids) > 1:
            result['identifier_conflict'] = True
        found = dict(matches[0], provider=name, doi=next(iter(dois), ''), pmid=next(iter(pmids), '') if len(pmids) == 1 else '',
                     abstract=max((str(m.get('abstract') or '') for m in matches), key=len))
        for earlier in gathered:
            if not had_doi and found['doi'] and earlier['doi'] and found['doi'] != earlier['doi']:
                return dict(record, enrichment='ambiguous')
            if found['pmid'] and earlier['pmid'] and found['pmid'] != earlier['pmid']:
                result['identifier_conflict'] = True
        gathered.append(found)
        for key in ('doi', 'pmid'):
            if found[key] and record.get(key) and found[key] != record[key]:
                result['identifier_conflict'] = True               # keep the vendor's identifier, flag for a person
            elif found[key] and not result.get(key) and not result.get('identifier_conflict'):
                result[key] = found[key]
                result.setdefault('identifier_source', name)
        text = ' '.join(str(found.get('abstract') or '').split())
        if text and not text.endswith(('...', '…')) and (not result.get('abstract') or is_truncated(result)):
            result['abstract'], result['abstract_source'] = text, name
            result.pop('abstract_truncated', None)
        if not result.get('year') and clean_year(found.get('year')):
            result['year'] = clean_year(found['year'])
        if not result.get('authors') and found.get('authors'):
            result['authors'] = as_authors(found['authors'])
            result['first_author'] = family_name(result['authors'][0])
        if not result.get('journal') and found.get('journals'):
            result['journal'] = next((j for j in found['journals'] if j), '')
    if result.get('identifier_conflict'):
        # A provider disagreed about the PMID: do not keep an identifier the alert did not give.
        for key in ('doi', 'pmid'):
            if not record.get(key):
                result[key] = ''
        result.pop('identifier_source', None)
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


def collect(output, store=None, registry=None, get=fetch, feed_get=fetch_feed, environ=os.environ, enrich_seconds=600, pause=0.15):
    """Stage every pending alert. Inbox objects are read, never moved: `archive` does that
    after the delivery commit has been pushed."""
    store = store or storage()
    registry = load_registry() if registry is None else registry
    output.mkdir(parents=True, exist_ok=True)
    ledger = store.get(LEDGER, {}) or {}
    done_messages, feed_state = ledger.get('messages', {}), ledger.get('feeds', {})
    candidates, report, items, seen_now = [], [], [], set()
    stamp = now()

    def search_row(alert, batch, date, parsed, kept, expected, truncated, outside, via):
        return dict(chapter=alert['chapter'], database=alert['database'], chapter_database=alert['chapter_database'], strategy=alert['strategy'],
                    alert_id=alert['id'], alert_name=alert['name'], query=alert['query'], date=date, via=via, batch=batch[:12],
                    id=f'monthly-alert-{alert["database"]}-{alert["strategy"]}-{batch[:12]}',
                    status='partial' if truncated else 'complete', truncated=bool(truncated), hits=expected, retrieved=parsed,
                    new_unique=kept, outside_window=outside)

    def admit(alert, batch, date, parsed, expected, truncated, via):
        kept = [r for r in parsed if not outside_window(r, alert)]
        candidates.extend(stage(r, alert, batch, i, date, truncated) for i, r in enumerate(kept, 1))
        report.append(search_row(alert, batch, date, len(parsed), len(kept), expected, truncated, len(parsed) - len(kept), via))

    for key in sorted(k for k in store.keys(INBOX) if k.endswith('.json')):
        envelope = store.get(key) or {}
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
                if message_key in done_messages:
                    item.update(duplicate=True, reason='export already delivered')
                    continue
                if not alert:
                    item.update(disposition='quarantine', reason=reason)
                    continue
                parsed, expected, truncated = parse_export(raw, envelope.get('filename'), envelope.get('format'))
                expected = envelope.get('expected_total') or expected
                truncated = bool(expected and len(parsed) < expected)
                via = 'export'
            else:
                raw = get_bytes(store, INBOX + inbox_id + '.eml')
                if raw is None:
                    raise ValueError('message file missing')
                message = read_message(raw)
                message_key = message['message_id'] or envelope.get('message_id') or 'id:' + inbox_id
                if message_key in done_messages or message_key in seen_now:
                    item.update(disposition='archive', duplicate=True, reason='message already processed')
                    continue
                text = '\n'.join([message['subject'], *message['texts']])
                platform = platform_of(message['sender'], text)
                alert, reason = map_alert(registry, platform, text, pinned=envelope.get('alert_id'))
                if not alert:
                    item.update(disposition='quarantine', reason=reason)
                    continue
                parsed, expected, truncated = parse_email(alert['platform'], message)
                via = 'forward' if message['forwarded'] else 'email'
            seen_now.add(message_key)
            item.update(alert=alert['id'], message_key=message_key, records=len(parsed), truncated=bool(truncated))
            admit(alert, inbox_id, str(envelope.get('received_at') or stamp), parsed, expected, truncated, via)
        except UNREADABLE as exc:                                   # one bad message must not block the rest
            item.update(disposition='quarantine', reason=f'unreadable: {type(exc).__name__}')

    by_id = {a['id']: a for a in registry}
    for alert_id, url in sorted(feed_addresses(store, environ).items()):
        alert = by_id.get(alert_id)
        entry = dict(id='rss:' + alert_id, kind='rss', alert=alert_id, disposition='none')
        try:
            if not alert or alert['status'] != 'active' or 'rss' not in alert.get('delivery', []):
                raise LookupError('feed is not tied to an active saved alert with RSS delivery')
            raw = feed_get(url)
            named, _ = map_alert(registry, alert['platform'], rss_channel_title(raw))
            if named and named['id'] != alert_id:
                raise LookupError('feed title names a different saved alert')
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

    deadline = time.monotonic() + enrich_seconds
    for index, row in enumerate(candidates):
        if time.monotonic() > deadline:
            row['enrichment'] = 'skipped'
            continue
        candidates[index] = enrich(row, get, pause=pause)

    quarantined = [i for i in items if i['disposition'] == 'quarantine']
    failed = [i for i in items if i['disposition'] == 'failed']
    summary = dict(collected_at=stamp, pending=len(items), processed=len(report), records=len(candidates),
                   quarantined=len(quarantined), failed=len(failed), truncated=sorted({r['alert_id'] for r in report if r['truncated']}),
                   searches=report, items=items)
    (output / 'alert-candidates.json').write_text(json.dumps(candidates, ensure_ascii=False, indent=2) + '\n')
    (output / 'alerts-report.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n')
    lines = [f'Saved alerts: {len(report)} delivered, {len(candidates)} records staged, {len(quarantined)} quarantined, {len(failed)} feeds failed.']
    lines += [f'- {r["chapter"]} / {r["database"]} / {r["strategy"]}: {r["status"]} ({r["retrieved"]} records)' for r in report]
    lines += [f'- quarantined {i["id"][:12]}: {i["reason"]}' for i in quarantined] + [f'- {i["alert"]}: {i["reason"]}' for i in failed]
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
    moved = 0
    for item in summary['items']:
        if item['disposition'] == 'feed':
            state = feeds.setdefault(item['alert'], {'seen': []})
            state['seen'] = (state['seen'] + [g for g in item['seen'] if g not in state['seen']])[-20000:]
            state['last_delivery'] = summary['collected_at']
        elif item['disposition'] in ('archive', 'quarantine'):
            raw = ('.export',) if item['kind'] == 'export' else ('.eml',)
            if item['disposition'] == 'quarantine':
                envelope = store.get(INBOX + item['id'] + '.json')
                if envelope is not None:
                    store.put(INBOX + item['id'] + '.json', dict(envelope, quarantine_reason=item.get('reason'), quarantined_at=now()))
            move(store, INBOX + item['id'], (QUARANTINE if item['disposition'] == 'quarantine' else ARCHIVE) + item['id'], raw)
            moved += 1
            if item.get('message_key') and item['disposition'] == 'archive':
                messages[item['message_key']] = dict(inbox_id=item['id'], alert=item.get('alert'), run=str(run_id), processed_at=now())
    ledger['updated'] = now()
    store.put(LEDGER, ledger)
    print(f'{moved} messages filed; ledger updated.')
    return moved


def import_export(alert_id, path, store=None, registry=None, expected_total=None, dry_run=False):
    """Upload one complete export for a saved alert; the next collect delivers it."""
    registry = load_registry() if registry is None else registry
    alert, reason = map_alert(registry, None, '', pinned=alert_id)
    if not alert:
        raise SystemExit(f'Cannot import: {reason}. Only active saved alerts are imported.')
    raw = Path(path).read_bytes()
    fmt = export_format(Path(path).name, raw)
    rows, _, _ = parse_export(raw, Path(path).name, fmt)
    digest = hashlib.sha256(raw).hexdigest()
    print(f'{alert["id"]}: {len(rows)} records in {Path(path).name}' + (f' (expected {expected_total})' if expected_total else ''))
    if dry_run:
        return digest[:32]
    store = store or storage()
    put_bytes(store, INBOX + digest[:32] + '.export', raw)
    store.put(INBOX + digest[:32] + '.json', dict(id=digest[:32], raw_sha256=digest, kind='export', format=fmt, alert_id=alert['id'],
                                                  filename=Path(path).name, trust='manual', received_at=now(), size=len(raw),
                                                  expected_total=expected_total))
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--wrangler', help='Path to a signed-in Wrangler (local use; CI uses CLOUDFLARE_API_TOKEN)')
    commands = parser.add_subparsers(dest='command', required=True)
    c = commands.add_parser('collect'); c.add_argument('--output', type=Path, required=True); c.add_argument('--enrich-minutes', type=float, default=10)
    a = commands.add_parser('archive'); a.add_argument('--output', type=Path, required=True); a.add_argument('--run-id', default='')
    i = commands.add_parser('import'); i.add_argument('--alert', required=True); i.add_argument('--file', type=Path, required=True)
    i.add_argument('--expected-total', type=int); i.add_argument('--dry-run', action='store_true')
    r = commands.add_parser('release'); r.add_argument('id'); r.add_argument('--alert')
    args = parser.parse_args(argv)
    if args.wrangler:
        os.environ['STROKE_KB_WRANGLER'] = args.wrangler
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
