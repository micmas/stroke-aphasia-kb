"""Saved-alert ingestion. Every title, abstract and address below is synthetic: the fixtures
reproduce the layout of vendor alerts, never licensed text or a private address."""
import hashlib
import json
import re
import subprocess
import sys
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import quote

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import monthly_alerts as A
import screening as S

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = A.load_registry(ROOT)
BY_ID = {a['id']: a for a in REGISTRY}
FEED = 'https://research.ebsco.com/rss/' + 'x' * 40          # stands in for a private feed address


def safelink(url):
    return 'https://aus01.safelinks.protection.outlook.com/?url=' + quote(url, safe='') + '&data=05%7C02%7Cx&reserved=0'


WOS_TITLES = ['Living with aphasia after stroke: a qualitative interview study of everyday talk',
              'Family perspectives on communication partner training in subacute rehabilitation',
              'Language: what people with aphasia want clinicians to understand']
# Layout of the Web of Science saved-search alert received for "Stroke KB Practice q1" on
# 10 December 2026: greeting, count sentence, "Showing X of the Y", then title / journal /
# snippet blocks. Record text is synthetic.
WOS_TEXT = '\n'.join([
    'Greetings! You have a saved search alert.', '',
    'Your saved search, "Stroke KB Practice q1", has 3 new records since your last alert.', '',
    'Showing 3 of the 3 new records:', '',
    WOS_TITLES[0] + ' <' + safelink('https://www.webofscience.com/wos/woscc/full-record/WOS:001234567800001') + '>',
    'APHASIOLOGY', 'Background: synthetic snippet about conversation at home that stops in the middle of a ...', '',
    WOS_TITLES[1], 'DISABILITY AND REHABILITATION', 'Purpose: synthetic snippet about families learning supported conversation ...', '',
    WOS_TITLES[2], 'INTERNATIONAL JOURNAL OF LANGUAGE & COMMUNICATION DISORDERS', 'Synthetic snippet on priorities named by people with aphasia ...', '',
    'View all new records', 'Manage your alerts', 'Clarivate'])


def make_email(sender, subject, text=None, html=None, message_id='<alert-1@vendor.test>', attachments=()):
    message = EmailMessage()
    message['From'], message['To'], message['Subject'], message['Message-ID'] = sender, 'alerts@example.test', subject, message_id
    message.set_content(text or 'This alert needs an HTML viewer.')
    if html:
        message.add_alternative(html, subtype='html')
    for name, data in attachments:
        message.add_attachment(data, maintype='application', subtype='octet-stream', filename=name)
    return message.as_bytes()


def wos_email(message_id='<wos-practice-q1@clarivate.test>'):
    return make_email('Web of Science Alerts <noreply@clarivate.com>', 'Web of Science Alert - Stroke KB Practice q1', WOS_TEXT, message_id=message_id)


class Store:
    """In-memory stand-in for the private bucket (the interface of collect_open_access.R2)."""
    def __init__(self):
        self.data = {}
    def get(self, key, default=None):
        return json.loads(self.data[key]) if key in self.data else default
    def put(self, key, value):
        self.data[key] = json.dumps(value).encode()
    def call(self, method, key='', data=None, query=None, content_type='application/json'):
        if method == 'GET': return self.data.get(key)
        if method == 'PUT': self.data[key] = data
    def delete(self, key):
        self.data.pop(key, None)
    def keys(self, prefix, limit=None):
        return [k for k in sorted(self.data) if k.startswith(prefix)]
    def deliver(self, raw, trust='vendor', received='2026-12-10T05:00:00.000Z', **extra):
        """What the inbound Worker stores for one message."""
        digest = hashlib.sha256(raw).hexdigest()
        self.data[f'{A.INBOX}{digest[:32]}.eml'] = raw
        self.put(f'{A.INBOX}{digest[:32]}.json', dict(id=digest[:32], raw_sha256=digest, trust=trust, received_at=received, size=len(raw), **extra))
        return digest[:32]


def no_network(url):
    raise AssertionError('unexpected network request')


def run_collect(tmp_path, store, **kwargs):
    kwargs.setdefault('get', lambda url: (_ for _ in ()).throw(OSError('offline')))
    return A.collect(tmp_path / 'out', store, REGISTRY, environ={}, pause=0, **kwargs)


# ------------------------------------------------------------------ registry

def test_registry_queries_are_the_canonical_saved_queries():
    config = S.load_strategies(ROOT)
    dysphagia = {d['id']: d['query'] for d in json.loads(subprocess.check_output(['node', '--input-type=module', '-e',
        "const m=await import(process.argv[1]);console.log(JSON.stringify(m.DATABASES))", (ROOT / 'explorer/dysphagia-search/data.js').as_uri()], text=True))}
    practice = {(f['database'], f['strategy']): f['query'] for f in json.loads((ROOT / 'screening/practice/import-manifest.json').read_text())['files']}
    active = [a for a in REGISTRY if a['status'] == 'active']
    assert {a['chapter'] for a in active} == {'aphasia', 'dysphagia', 'practice'} and len(active) == 19
    for alert in REGISTRY:
        assert alert['status'] in ('active', 'draft', 'not_set_up')
        assert alert['query_sha256'] == hashlib.sha256(alert['query'].encode()).hexdigest()
        if alert['chapter'] == 'dysphagia':                    # includes the two not-yet-scheduled Cochrane entries
            assert alert['query'] == dysphagia[alert['chapter_database']]
        elif alert['chapter'] == 'practice':
            assert alert['query'] == practice[(alert['chapter_database'], alert['strategy'])]
        elif alert['status'] == 'active':
            assert alert['query'] == S.query_for_run(config, 'all_questions', alert['database'])
    assert len(REGISTRY) == len(BY_ID)


def test_aphasia_translations_stay_drafts_until_the_protocol_is_amended():
    drafts = {a['id'] for a in REGISTRY if a['status'] == 'draft'}
    assert drafts == {'aphasia-embase', 'aphasia-cinahl', 'aphasia-web-of-science'}
    protocol = S.strategy(S.load_strategies(ROOT), S.ALL_QUESTIONS)
    assert not any(protocol.get(db) for db in ('embase', 'cinahl', 'web_of_science'))   # the locked protocol has no such strings
    for alert_id in drafts:
        assert BY_ID[alert_id]['set_up'] is None and 'v7' in BY_ID[alert_id]['note']
        assert A.map_alert(REGISTRY, None, '', pinned=alert_id) == (None, f'alert {alert_id} is draft')


def test_registry_holds_no_private_address():
    text = (ROOT / A.REGISTRY).read_text()
    assert '/rss/' not in text and 'ebsco.com/' not in text
    assert not re.search(r'[\w.+-]+@[\w-]+\.[\w.]+', text)
    assert {a['expires'] for a in REGISTRY if a['platform'] == 'ebscohost' and a['status'] == 'active'} == {'2027-12-10'}
    assert all('query' not in a for a in A.public_registry(REGISTRY))


# ------------------------------------------------------------------ names

@pytest.mark.parametrize('name', ['Smith J', 'Smith, John', 'Smith JA', 'John Smith', 'Smith'])
def test_surname_forms_agree(name):
    assert A.surname(name) == 'smith'


def test_compound_and_single_surnames():
    assert A.surname('Palazzo') == 'palazzo'
    assert A.surname('van der Berg, Anna') == A.surname('van der Berg A') == A.surname('Anna van der Berg') == 'vanderberg'
    assert A.family_name('Masson-Trottier M') == 'Masson-Trottier'
    # screen.py keeps only the first word of a compound surname; that still agrees.
    assert A.surnames_agree({'first_author': 'van'}, {'authors': ['van der Berg A', 'Smith J']}) is True
    assert A.surnames_agree({'authors': 'Smith J, Jones K'}, {'authors': ['Smith, John']}) is True
    assert A.surnames_agree({'authors': ['Smith J']}, {'authors': ['Palazzo F']}) is False
    assert A.surnames_agree({'authors': ['Smith J']}, {'title': 'no author known'}) is None


# ------------------------------------------------------------------ mapping

def test_alert_maps_by_name_within_the_senders_platform():
    text = 'Your saved search, "Stroke KB Practice q1", has 3 new records'
    assert A.map_alert(REGISTRY, 'web_of_science', text)[0]['id'] == 'practice-web-of-science-q1'
    assert A.map_alert(REGISTRY, 'scopus', text)[0]['id'] == 'practice-scopus-q1'
    assert A.map_alert(REGISTRY, 'scopus', text.replace('q1', 'q2'))[0]['id'] == 'practice-scopus-q2'
    assert A.map_alert(REGISTRY, 'scopus', text.replace('q1', 'q12'))[0] is None
    # The same name exists on three platforms: without a platform it is not guessed.
    alert, reason = A.map_alert(REGISTRY, None, text)
    assert alert is None and reason.startswith('ambiguous')
    assert A.map_alert(REGISTRY, 'ebscohost', 'Alert: Stroke KB Practice q1 – MEDLINE')[0]['id'] == 'practice-medline-q1'
    assert A.map_alert(REGISTRY, 'ebscohost', 'Alert: Stroke KB Practice q1')[0] is None
    assert A.map_alert(REGISTRY, 'web_of_science', 'Stroke KB Dysphagia pilot v0.2 - check eligibility from 2000')[0]['id'] == 'dysphagia-web-of-science'


def test_alert_maps_by_query_text_and_refuses_conflicts_and_drafts():
    scopus = BY_ID['practice-scopus-q2']
    body = 'Search:\n' + scopus['query'].replace(' OR ', '\n OR ').replace('"', '“', 1)
    assert A.map_alert(REGISTRY, 'scopus', body)[0]['id'] == 'practice-scopus-q2'
    assert A.map_alert(REGISTRY, None, body)[0]['id'] == 'practice-scopus-q2'
    assert A.map_alert(REGISTRY, 'scopus', body + '\nAlert name: Stroke KB Practice q1') == (None, 'query text and alert name point to different saved alerts')
    # EBSCOhost: MEDLINE and CINAHL share one query string; the name settles it, or nothing does.
    shared = BY_ID['practice-cinahl-q1']['query']
    assert A.map_alert(REGISTRY, 'ebscohost', shared)[0] is None
    assert A.map_alert(REGISTRY, 'ebscohost', shared + '\nStroke KB Practice q1 - CINAHL')[0]['id'] == 'practice-cinahl-q1'
    draft = BY_ID['aphasia-web-of-science']
    assert A.map_alert(REGISTRY, 'web_of_science', draft['query']) == (None, 'alert aphasia-web-of-science is draft')
    assert A.map_alert(REGISTRY, 'web_of_science', 'An unrelated newsletter')[0] is None


def test_platform_comes_from_the_original_sender():
    assert A.platform_of('noreply@clarivate.com', '') == 'web_of_science'
    assert A.platform_of('alerts@email.scopus.com', '') == 'scopus'
    assert A.platform_of('ephost@epnet.com', '') == 'ebscohost'
    assert A.platform_of('someone@uq.edu.au', 'Your Embase email alert') == 'embase'
    assert A.platform_of('someone@uq.edu.au', 'Scopus and Embase news') is None
    # Elsevier sends both products: the subject decides even when an abstract names the other one.
    assert A.platform_of('alerts@elsevier.com', 'Scopus search alert\nWe searched Embase and CINAHL for trials') == 'scopus'
    assert A.platform_of('a@notclarivate.com', '') is None


# ------------------------------------------------------------------ parsers

def test_web_of_science_alert_email():
    message = A.read_message(wos_email())
    assert message['sender'] == 'noreply@clarivate.com' and not message['forwarded']
    records, expected, truncated = A.parse_wos(message['texts'][0])
    assert (expected, truncated) == (3, False)
    assert [r['title'] for r in records] == WOS_TITLES            # a title starting "Language:" is still a title
    assert [r['journal'] for r in records] == ['APHASIOLOGY', 'DISABILITY AND REHABILITATION', 'INTERNATIONAL JOURNAL OF LANGUAGE & COMMUNICATION DISORDERS']
    assert all(r['abstract'].endswith('...') and r['abstract_truncated'] for r in records)
    assert all(not r['authors'] and r['year'] is None and not r['doi'] for r in records)   # title-only records
    assert records[0]['source_url'] == 'https://www.webofscience.com/wos/woscc/full-record/WOS:001234567800001'
    assert records[0]['accession'] == 'WOS:001234567800001' and 'safelinks' not in json.dumps(records)


def test_web_of_science_partial_and_empty_alerts():
    partial = WOS_TEXT.replace('has 3 new records', 'has 47 new records').replace('Showing 3 of the 3', 'Showing 3 of the 47')
    records, expected, truncated = A.parse_wos(partial)
    assert (len(records), expected, truncated) == (3, 47, True)
    single = 'Greetings! You have a saved search alert.\n\nYour saved search, "X", has 1 new record.\n\nShowing 1 of the 1 new record:\n\nOne title long enough to be a title\nBRAIN\nSnippet ...\n\nView all new records'
    assert [len(A.parse_wos(single)[0]), *A.parse_wos(single)[1:]] == [1, 1, False]
    # An HTML-only layout that puts every line in its own block is regrouped by the shown count.
    spaced = WOS_TEXT.replace('\nAPHASIOLOGY', '\n\nAPHASIOLOGY').replace('\nBackground', '\n\nBackground').replace('\nDISABILITY', '\n\nDISABILITY') \
        .replace('\nPurpose', '\n\nPurpose').replace('\nINTERNATIONAL', '\n\nINTERNATIONAL').replace('\nSynthetic', '\n\nSynthetic')
    assert [r['title'] for r in A.parse_wos(spaced)[0]] == WOS_TITLES
    # Unrecognised layout: nothing is invented and the alert is flagged for a full export.
    assert A.parse_wos('Greetings! Something new entirely.') == ([], None, True)


def scopus_text(shown, total):
    lines = [f'Your search alert called "Stroke KB Practice q1" has found {total} new results.', '', f'Showing {shown} of {total} results', '']
    for i in range(1, shown + 1):
        lines += [f'{i}. Synthetic Scopus title number {i} about aphasia services', 'Smith, J., Jones, K., van der Berg, A.',
                  f'Journal of Synthetic Studies, 2026, {i}(2), pp. 10-20', f'<{safelink(f"https://www.scopus.com/record/display.uri?eid=2-s2.0-8500000{i:04d}&origin=alert")}>', '']
    return '\n'.join(lines + ['View all new results in Scopus', 'Copyright Elsevier B.V.'])


def test_scopus_alert_is_capped_at_25_records():
    records, expected, truncated = A.parse_scopus(scopus_text(25, 40))
    assert (len(records), expected, truncated) == (25, 40, True)
    first = records[0]
    assert first['title'] == 'Synthetic Scopus title number 1 about aphasia services'
    assert first['authors'] == ['Smith, J.', 'Jones, K.', 'van der Berg, A.'] and first['journal'] == 'Journal of Synthetic Studies' and first['year'] == 2026
    assert first['accession'] == '2-s2.0-85000000001' and first['source_url'].startswith('https://www.scopus.com/record/')
    assert A.parse_scopus(scopus_text(3, 3))[1:] == (3, False)
    # A full page with no stated total cannot be shown to be complete.
    unstated = scopus_text(25, 40).replace('has found 40 new results.', '').replace('Showing 25 of 40 results', '')
    assert A.parse_scopus(unstated)[1:] == (None, True)
    assert A.parse_scopus('Your search alert "X" has found 0 new results.') == ([], 0, False)


EMBASE_HTML = '''<html><head><title>Embase</title><style>p{color:red}</style></head><body>
<p>Embase email alert: Stroke KB Dysphagia pilot v0.2</p><p>Results: 2</p>
<table><tr><td>1. Synthetic trial of swallowing therapy after stroke</td></tr>
<tr><td>Nguyen T., O'Brien S.</td></tr><tr><td>Dysphagia 2026 41:3 (201-210)</td></tr>
<tr><td>Abstract: Background. A synthetic abstract in two parts.</td></tr><tr><td>Methods and results continue here.</td></tr>
<tr><td>DOI: 10.1000/synthetic.1</td></tr><tr><td>PUI: L2030000001</td></tr>
<tr><td><a href="https://www.embase.com/records?id=L2030000001">View record</a></td></tr></table>
<table><tr><td>2. Screening for dysphagia in acute stroke units: synthetic cohort</td></tr>
<tr><td>Lee K.</td></tr><tr><td>Stroke 1998 29:1 (1-9)</td></tr><tr><td>Abstract: An older synthetic record.</td></tr></table>
<p>To stop receiving this alert, manage your email alerts.</p></body></html>'''


def test_embase_html_alert():
    message = A.read_message(make_email('Embase <embase-alerts@elsevier.com>', 'Embase email alert', html=EMBASE_HTML))
    records, expected, truncated = A.parse_email('embase', message)
    assert (len(records), expected, truncated) == (2, 2, False)
    first = records[0]
    assert first['title'] == 'Synthetic trial of swallowing therapy after stroke' and first['authors'] == ['Nguyen T.', "O'Brien S."]
    assert first['journal'] == 'Dysphagia' and first['year'] == 2026 and first['doi'] == '10.1000/synthetic.1'
    assert first['abstract'] == 'Background. A synthetic abstract in two parts. Methods and results continue here.'
    assert first['accession'] == 'L2030000001' and first['source_url'] == 'https://www.embase.com/records?id=L2030000001'
    assert records[1]['year'] == 1998
    assert A.platform_of(message['sender'], '\n'.join(message['texts'])) == 'embase'   # elsevier.com alone does not say which product


EBSCO_TEXT = '''EBSCOhost search alert: Stroke KB Practice q2 - CINAHL
2 new results

Title: Meaningful change after aphasia therapy: synthetic survey
Authors: Garcia, Maria; Chen, Wei
Source: Journal of Synthetic Nursing; Dec2026, Vol. 12 Issue 4, p1-9
Abstract: A complete synthetic abstract.
DOI: 10.1000/synthetic.2
Accession Number: 180000001
Persistent link: https://research.ebsco.com/linkprocessor/plink?id=abc

Title: Summary: what matters to families (synthetic)
Authors: Okafor, N.
Source: Synthetic Rehabilitation Review. 2026;8(1):22-30
'''
RIS = 'TY  - JOUR\nTI  - Exported synthetic record one\nAU  - Brown, Alex\nPY  - 2026\nJO  - Synthetic Journal\nDO  - https://doi.org/10.1000/Synthetic.3\nAB  - Full exported abstract.\nAN  - 180000009\nER  - \n' \
      'TY  - JOUR\nTI  - Exported synthetic record two\nAU  - Green, Sam\nPY  - 1995\nER  - \n'


def test_ebsco_email_body_and_ris_attachment():
    records, expected, truncated = A.parse_ebsco(EBSCO_TEXT)
    assert (len(records), expected, truncated) == (2, 2, False)
    assert records[0]['authors'] == ['Garcia, Maria', 'Chen, Wei'] and records[0]['journal'] == 'Journal of Synthetic Nursing' and records[0]['year'] == 2026
    assert records[0]['doi'] == '10.1000/synthetic.2' and records[0]['accession'] == '180000001'
    assert records[1]['title'] == 'Summary: what matters to families (synthetic)' and records[1]['journal'] == 'Synthetic Rehabilitation Review'
    # A structured attachment is complete and wins over the body.
    attached = A.read_message(make_email('EBSCOhost <ephost@epnet.com>', 'Alert', EBSCO_TEXT, attachments=[('results.ris', RIS.encode())]))
    records, expected, truncated = A.parse_email('ebscohost', attached)
    assert [r['title'] for r in records] == ['Exported synthetic record one', 'Exported synthetic record two'] and truncated is False
    assert records[0]['doi'] == '10.1000/synthetic.3' and records[0]['accession'] == '180000009' and records[0]['pmid'] == ''


def test_manual_exports_ris_nbib_csv():
    assert A.parse_export(RIS.encode(), 'export.ris')[1:] == (2, False)
    nbib = 'PMID- 40000001\nTI  - NBIB synthetic record\nFAU - Brown, Alex\nDP  - 2026 Dec\nJT  - Synthetic Journal\nLID - 10.1000/synthetic.4 [doi]\nAB  - Abstract.\n'
    rows, total, _ = A.parse_export(nbib.encode(), 'pubmed.nbib')
    assert total == 1 and rows[0]['pmid'] == '40000001' and rows[0]['doi'] == '10.1000/synthetic.4'
    csv_text = '﻿Authors,Title,Year,Source title,DOI,Abstract,PubMed ID,EID\n"Brown A.; Green S.","CSV synthetic record",2026,"Synthetic Journal",10.1000/synthetic.5,"Abstract, with a comma.",40000002,2-s2.0-1\n'
    rows, total, _ = A.parse_export(csv_text.encode(), 'scopus.csv')
    assert total == 1 and rows[0]['authors'] == ['Brown A.', 'Green S.'] and rows[0]['year'] == 2026 and rows[0]['accession'] == '2-s2.0-1'
    with pytest.raises(ValueError):
        A.parse_export(b'TY  - JOUR\nTI  - No end tag\n', 'broken.ris')
    with pytest.raises(ValueError):
        A.parse_export(b'%PDF-1.7', 'paper.pdf')


RSS_EMPTY = '<?xml version="1.0"?><rss version="2.0"><channel><title>Stroke KB Practice q1 - MEDLINE</title><link>https://research.ebsco.com</link><item><title>No records found</title></item></channel></rss>'
RSS = '''<?xml version="1.0" encoding="UTF-8"?><rss version="2.0" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:prism="http://prismstandard.org/namespaces/basic/2.0/">
<channel><title>Stroke KB Practice q1 - MEDLINE</title><link>%s</link>
<item><title>Feed synthetic record one</title><link>https://research.ebsco.com/linkprocessor/plink?id=one</link><guid>one</guid>
<description>&lt;p&gt;Authors: Brown, Alex; Green, Sam&lt;/p&gt;&lt;p&gt;Source: Synthetic Journal; 2026, Vol. 3&lt;/p&gt;&lt;p&gt;Abstract: Feed abstract text.&lt;/p&gt;&lt;p&gt;DOI: 10.1000/synthetic.6&lt;/p&gt;</description>
<pubDate>Tue, 05 Jan 2027 10:00:00 GMT</pubDate></item>
<item><title>Feed synthetic record two</title><link>%s</link><guid>two</guid><dc:creator>White, Robin</dc:creator>
<prism:publicationName>Other Synthetic Journal</prism:publicationName><prism:doi>10.1000/synthetic.7</prism:doi>
<description>Plain description text.</description><pubDate>Tue, 05 Jan 2027 10:00:00 GMT</pubDate></item>
</channel></rss>''' % (FEED, FEED)


def test_ebsco_rss_feed_and_its_placeholder():
    assert A.parse_rss(RSS_EMPTY.encode()) == ([], None, False)
    assert A.rss_channel_title(RSS_EMPTY.encode()) == 'Stroke KB Practice q1 - MEDLINE'
    records, expected, truncated = A.parse_rss(RSS.encode())
    assert (len(records), expected, truncated) == (2, None, False)
    one, two = records
    assert one['authors'] == ['Brown, Alex', 'Green, Sam'] and one['journal'] == 'Synthetic Journal' and one['year'] == 2026
    assert one['abstract'] == 'Feed abstract text.' and one['doi'] == '10.1000/synthetic.6' and one['feed_date'].startswith('Tue, 05 Jan 2027')
    assert two['authors'] == ['White, Robin'] and two['journal'] == 'Other Synthetic Journal' and two['doi'] == '10.1000/synthetic.7'
    assert two['year'] is None                                  # the feed date is not a publication year
    staged = [A.stage(r, BY_ID['practice-medline-q1'], 'f' * 32, i, '2027-01-05T20:17:00+00:00', False) for i, r in enumerate(records, 1)]
    assert staged[0]['sources'][0]['source_url'] == 'https://research.ebsco.com/linkprocessor/plink?id=one'
    assert 'source_url' not in staged[1]['sources'][0] and '/rss/' not in json.dumps(staged)   # the feed address is never kept


# ------------------------------------------------------------------ forwards

def test_outlook_inline_forward_and_safe_links():
    body = '\n'.join(['FYI', '', '________________________________', 'From: Web of Science Alerts <noreply@clarivate.com>',
                      'Sent: Thursday, 10 December 2026 3:45 PM', 'To: Researcher <researcher@example.test>', 'Subject: Web of Science Alert - Stroke KB Practice q1', '', WOS_TEXT])
    message = A.read_message(make_email('Researcher <researcher@example.test>', 'FW: Web of Science Alert - Stroke KB Practice q1', body, message_id='<fw-1@outlook.test>'))
    assert message['forwarded'] and message['sender'] == 'noreply@clarivate.com' and message['subject'] == 'Web of Science Alert - Stroke KB Practice q1'
    assert message['texts'][0].startswith('Greetings! You have a saved search alert.')
    assert [r['title'] for r in A.parse_wos(message['texts'][0])[0]] == WOS_TITLES
    assert A.unwrap_link(safelink(safelink('https://example.test/a?b=1&c=2'))) == 'https://example.test/a?b=1&c=2'
    assert A.unwrap_link('https://example.test/?url=https%3A%2F%2Fevil.test') == 'https://example.test/?url=https%3A%2F%2Fevil.test'


def test_forward_as_attachment_keeps_the_original_message_id():
    import email
    outer = EmailMessage()
    outer['From'], outer['Subject'], outer['Message-ID'] = 'researcher@example.test', 'Fwd: alert', '<outer@outlook.test>'
    outer.set_content('See attached.')
    outer.add_attachment(email.message_from_bytes(wos_email(), policy=email.policy.default))
    message = A.read_message(outer.as_bytes())
    assert message['forwarded'] and message['message_id'] == '<wos-practice-q1@clarivate.test>' and message['sender'] == 'noreply@clarivate.com'
    assert A.parse_email('web_of_science', message)[1:] == (3, False)


# ------------------------------------------------------------------ window, staging, enrichment

def test_only_a_known_earlier_year_is_outside_the_window():
    dysphagia, practice = BY_ID['dysphagia-embase'], BY_ID['practice-embase-q1']
    assert A.outside_window({'year': 1998}, dysphagia) and not A.outside_window({'year': 2000}, dysphagia)
    assert not A.outside_window({'year': None}, dysphagia)       # unknown year is admitted for a person to judge
    assert not A.outside_window({'year': 1975}, practice)        # Practice has no year limit


def test_staged_record_carries_chapter_native_database_and_true_search_id():
    record = A.parse_wos(WOS_TEXT)[0][0]
    staged = A.stage(record, BY_ID['dysphagia-web-of-science'], 'abcdef0123456789abcdef0123456789', 1, '2026-12-10T05:00:00.000Z', True)
    assert staged['chapter'] == 'dysphagia' and staged['authors'] == [] and staged['first_author'] == '' and staged['doi'] == '' and staged['pmid'] == ''
    source = staged['sources'][0]
    assert source['database'] == 'wos' and source['search'] == 'monthly-alert-web_of_science-stroke_swallowing-abcdef012345'
    assert source['file'] == 'alerts/web_of_science/abcdef012345' and source['truncated'] is True and source['alert_name'] == 'Stroke KB Dysphagia pilot v0.2'
    assert staged['abstract_source'] == 'alert:web_of_science' and staged['abstract_truncated'] is True


def provider(name, rows):
    return name, lambda record, get: iter(rows)


def test_enrichment_by_exact_doi_never_overwrites_vendor_identifiers():
    record = dict(title='A synthetic title', doi='10.1000/a', pmid='111', journal='J', year=2026, authors=['Smith J'], abstract='Cut off ...')
    hit = dict(doi='https://doi.org/10.1000/A', pmid='222', title='Another wording', journals=['Other'], year=2025, authors=['X'], abstract='The whole abstract.')
    other = dict(hit, doi='10.1000/b', abstract='Wrong paper.')
    out = A.enrich(record, no_network, [provider('europe_pmc', [other, hit])])
    assert out['doi'] == '10.1000/a' and out['pmid'] == '111' and out['identifier_conflict'] is True
    assert out['abstract'] == 'The whole abstract.' and out['abstract_source'] == 'europe_pmc' and out['year'] == 2026 and out['authors'] == ['Smith J']
    # A complete vendor abstract is kept; a missing PMID is filled.
    full = dict(record, pmid='', abstract='Vendor abstract, complete.', abstract_source='alert:scopus')
    out = A.enrich(full, no_network, [provider('europe_pmc', [hit])])
    assert out['abstract'] == 'Vendor abstract, complete.' and out['abstract_source'] == 'alert:scopus' and out['pmid'] == '222' and 'identifier_conflict' not in out
    assert A.enrich(record, no_network, [provider('europe_pmc', [other])]) == record


def test_enrichment_without_doi_needs_one_agreeing_match():
    record = dict(title='Living with aphasia after stroke: a qualitative interview study', doi='', pmid='', journal='APHASIOLOGY', year=None, authors=[], abstract='Snippet ...', abstract_truncated=True)
    match = dict(doi='10.1000/x', pmid='333', title='Living with Aphasia after Stroke - A Qualitative Interview Study.', journals=['Aphasiology', 'Aphasiol'], year=2026,
                 authors=['Smith, John', 'Jones, Kate'], abstract='Complete abstract.')
    out = A.enrich(record, no_network, [provider('europe_pmc', [match]), provider('crossref', [dict(match, pmid='', abstract='')])])
    assert (out['doi'], out['pmid'], out['abstract'], out['abstract_source']) == ('10.1000/x', '333', 'Complete abstract.', 'europe_pmc')
    assert out['year'] == 2026 and out['authors'] == ['Smith, John', 'Jones, Kate'] and out['first_author'] == 'Smith' and 'abstract_truncated' not in out
    assert out['enrichment'] == 'europe_pmc+crossref'
    # Same title in another journal, or a different year when the year is known: not the same work.
    assert A.enrich(record, no_network, [provider('europe_pmc', [dict(match, journals=['Brain'])])]) == record
    assert A.enrich(dict(record, year=2024), no_network, [provider('europe_pmc', [match])]) == dict(record, year=2024)
    assert A.enrich(dict(record, journal=''), no_network, [provider('europe_pmc', [match])]) == dict(record, journal='')
    # Two different papers share title and journal, or providers disagree: nothing is taken.
    assert A.enrich(record, no_network, [provider('europe_pmc', [match, dict(match, doi='10.1000/y')])]) == dict(record, enrichment='ambiguous')
    assert A.enrich(record, no_network, [provider('europe_pmc', [match]), provider('crossref', [dict(match, doi='10.1000/z')])]) == dict(record, enrichment='ambiguous')
    # A provider outage is recorded, not fatal.
    def down(record, get): raise OSError('offline')
    out = A.enrich(record, no_network, [('europe_pmc', down), provider('crossref', [match])])
    assert out['doi'] == '10.1000/x' and out['enrichment_errors'] == ['europe_pmc: OSError']


def test_europe_pmc_provider_reads_the_core_result():
    payload = {'resultList': {'result': [{'source': 'MED', 'id': '444', 'pmid': '444', 'doi': '10.1000/A', 'title': 'A synthetic title.', 'pubYear': '2026',
               'journalInfo': {'journal': {'title': 'Aphasiology', 'isoabbreviation': 'Aphasiology'}}, 'authorList': {'author': [{'fullName': 'Smith J'}]},
               'abstractText': '<h4>Background</h4>Whole abstract.'}]}}
    seen = []
    def get(url):
        seen.append(url); return json.dumps(payload).encode()
    out = A.enrich(dict(title='A synthetic title', doi='10.1000/a', pmid='', journal='', year=None, authors=[], abstract=''), get, [('europe_pmc', A.europe_pmc)])
    assert (out['pmid'], out['abstract'], out['journal'], out['authors']) == ('444', 'BackgroundWhole abstract.', 'Aphasiology', ['Smith J'])
    assert 'DOI%3A%2210.1000%2Fa%22' in seen[0] and '@' not in seen[0]


# ------------------------------------------------------------------ collect / archive / import / release

def test_collect_stages_alerts_and_only_archive_moves_mail(tmp_path):
    store = Store()
    inbox_id = store.deliver(wos_email())
    newsletter = store.deliver(make_email('news@clarivate.com', 'Product news', 'Nothing about a saved search.', message_id='<news@clarivate.test>'))
    before = dict(store.data)
    summary = run_collect(tmp_path, store)
    assert store.data == before                                  # collect reads; it never files or deletes
    assert (summary['pending'], summary['processed'], summary['records'], summary['quarantined']) == (2, 1, 3, 1)
    staged = json.loads((tmp_path / 'out/alert-candidates.json').read_text())
    assert [r['title'] for r in staged] == WOS_TITLES and {r['chapter'] for r in staged} == {'practice'}
    assert staged[0]['sources'][0]['search'] == f'monthly-alert-web_of_science-q1-{inbox_id[:12]}' and staged[0]['sources'][0]['date'] == '2026-12-10T05:00:00.000Z'
    row = summary['searches'][0]
    assert (row['alert_id'], row['database'], row['chapter_database'], row['status'], row['hits'], row['retrieved'], row['new_unique']) == \
        ('practice-web-of-science-q1', 'web_of_science', 'web_of_science', 'complete', 3, 3, 3)
    assert all(r['enrichment_errors'] for r in staged)           # offline: records are staged as the vendor sent them

    assert A.archive(tmp_path / 'out', store, run_id='77') == 2
    assert not store.keys(A.INBOX)
    assert f'{A.ARCHIVE}{inbox_id}.eml' in store.data and f'{A.QUARANTINE}{newsletter}.eml' in store.data
    assert store.get(f'{A.QUARANTINE}{newsletter}.json')['quarantine_reason'] == 'no saved alert matches this message'
    ledger = store.get(A.LEDGER)
    assert ledger['messages']['<wos-practice-q1@clarivate.test>']['run'] == '77' and '<news@clarivate.test>' not in ledger['messages']

    # The same alert arriving again (another route, same Message-ID) is filed, not delivered twice.
    store.deliver(make_email('Web of Science Alerts <noreply@clarivate.com>', 'Web of Science Alert - Stroke KB Practice q1', WOS_TEXT + '\n(resent)', message_id='<wos-practice-q1@clarivate.test>'))
    again = run_collect(tmp_path, store)
    assert (again['pending'], again['processed'], again['records']) == (1, 0, 0) and again['items'][0]['duplicate'] is True
    assert run_collect(tmp_path, Store())['pending'] == 0


def test_collect_reads_feeds_without_keeping_their_address(tmp_path, capsys):
    store = Store()
    store.put(A.FEEDS, {'practice-medline-q1': FEED, 'practice-cinahl-q1': FEED + 'b', 'aphasia-cinahl': FEED + 'c', 'practice-psycinfo-q1': FEED + 'd'})
    def feed_get(url):
        if url == FEED: return RSS.encode()
        if url == FEED + 'b': return RSS_EMPTY.replace('MEDLINE', 'CINAHL').encode()
        if url == FEED + 'd': raise OSError(f'cannot reach {url}')
        raise AssertionError('a draft alert feed must not be fetched')
    summary = run_collect(tmp_path, store, feed_get=feed_get)
    assert (summary['processed'], summary['records'], summary['failed']) == (1, 2, 2)
    assert {i['alert']: i['disposition'] for i in summary['items']} == {'aphasia-cinahl': 'failed', 'practice-medline-q1': 'feed', 'practice-psycinfo-q1': 'failed'}
    assert summary['searches'][0]['via'] == 'rss' and summary['searches'][0]['hits'] is None
    written = ''.join(p.read_text() for p in (tmp_path / 'out').iterdir()) + capsys.readouterr().out
    assert '/rss/' not in written and FEED not in written
    # Until archive records the items, a retry stages the same batch; afterwards nothing is new.
    assert run_collect(tmp_path, store, feed_get=feed_get)['searches'][0]['batch'] == summary['searches'][0]['batch']
    (tmp_path / 'out/alerts-report.json').write_text(json.dumps(summary))
    A.archive(tmp_path / 'out', store)
    assert len(store.get(A.LEDGER)['feeds']['practice-medline-q1']['seen']) == 2
    assert run_collect(tmp_path, store, feed_get=feed_get)['processed'] == 0
    # A feed whose title names another saved alert is refused.
    wrong = Store(); wrong.put(A.FEEDS, {'practice-cinahl-q1': FEED})
    refused = run_collect(tmp_path, wrong, feed_get=lambda url: RSS.encode())
    assert refused['records'] == 0 and refused['items'][0]['reason'] == 'feed title names a different saved alert'
    assert A.fetch_feed.__name__ and pytest.raises(ValueError, A.fetch_feed, 'https://example.test/rss/abc')


def test_import_and_release_round_trip(tmp_path):
    store, export = Store(), tmp_path / 'scopus_full.ris'
    export.write_text(RIS)
    with pytest.raises(SystemExit):
        A.import_export('aphasia-embase', export, store, REGISTRY)            # drafts are never imported
    assert A.import_export('dysphagia-scopus', export, store, REGISTRY, dry_run=True) and not store.data
    inbox_id = A.import_export('dysphagia-scopus', export, store, REGISTRY, expected_total=2)
    assert store.data[f'{A.INBOX}{inbox_id}.export'] == RIS.encode() and store.get(f'{A.INBOX}{inbox_id}.json')['alert_id'] == 'dysphagia-scopus'
    summary = run_collect(tmp_path, store)
    A.archive(tmp_path / 'out', store, run_id='88')
    A.import_export('dysphagia-scopus', export, store, REGISTRY)           # the same file uploaded again is filed, not redelivered
    assert run_collect(tmp_path, store)['records'] == 0
    (tmp_path / 'out/alerts-report.json').write_text(json.dumps(summary))
    row = summary['searches'][0]
    # One record is from 1995: before the Dysphagia window, so it is counted but not staged.
    assert (row['via'], row['status'], row['retrieved'], row['new_unique'], row['outside_window']) == ('export', 'complete', 2, 1, 1)
    assert summary['items'][0]['records'] == 2 and summary['records'] == 1

    # A message the Worker quarantined (unknown sender) is delivered once a person releases it.
    held = Store()
    held_id = held.deliver(wos_email(), trust='quarantine')
    for suffix in ('.eml', '.json'):
        held.data[f'{A.QUARANTINE}{held_id}{suffix}'] = held.data.pop(f'{A.INBOX}{held_id}{suffix}')
    assert run_collect(tmp_path, held)['pending'] == 0
    A.release(held_id, held)
    assert held.get(f'{A.INBOX}{held_id}.json')['trust'] == 'released' and not held.keys(A.QUARANTINE)
    assert run_collect(tmp_path, held)['records'] == 3
    with pytest.raises(SystemExit):
        A.release('missing', held)
