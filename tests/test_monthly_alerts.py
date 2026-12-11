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
    registry = kwargs.pop('registry', REGISTRY)
    return A.collect(tmp_path / 'out', store, registry, environ={}, pause=0, **kwargs)


# ------------------------------------------------------------------ registry

def test_registry_queries_are_the_canonical_saved_queries():
    config = S.load_strategies(ROOT)
    dysphagia = {d['id']: d['query'] for d in json.loads(subprocess.check_output(['node', '--input-type=module', '-e',
        "const m=await import(process.argv[1]);console.log(JSON.stringify(m.DATABASES))", (ROOT / 'explorer/dysphagia-search/data.js').as_uri()], text=True))}
    practice = {(f['database'], f['strategy']): f['query'] for f in json.loads((ROOT / 'screening/practice/import-manifest.json').read_text())['files']}
    active = [a for a in REGISTRY if a['status'] == 'active']
    assert {a['chapter'] for a in active} == {'aphasia', 'dysphagia', 'practice'} and len(active) == 22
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


APHASIA_TRANSLATIONS = {'aphasia-embase', 'aphasia-cinahl', 'aphasia-web-of-science'}


def test_aphasia_v7_translations_are_active_and_match_the_amended_protocol():
    config = S.load_strategies(ROOT)
    assert config['version'] == 7 and config['status'] == 'locked'
    assert not any(a['status'] == 'draft' for a in REGISTRY)
    for alert_id in APHASIA_TRANSLATIONS:
        alert = BY_ID[alert_id]
        assert alert['status'] == 'active' and alert['set_up'] == '2026-12-11'
        assert 'v7' in alert['name'] and 'Protocol v7' in alert['note']
        assert alert['query'] == S.query_for_run(config, S.ALL_QUESTIONS, alert['database'])
        assert A.map_alert(REGISTRY, None, '', pinned=alert_id) == (alert, None)
    # Frozen canonical v6 queries: adding databases must not silently alter existing searches.
    unchanged = {'pubmed': '0e61dd76ac877a06c64f91ab93b42f3db74cfae1da50822d18bff1f1eea02a7b',
                 'scopus': '08646e1b9eda9a8a3663c8ec59840898749610fba3b503d46ceefaaeff824637',
                 'psycinfo': '0b66f1f6391c1c258149b7f6ab539f856add9cb6377b994ead1260f426a62196'}
    for database, digest in unchanged.items():
        assert hashlib.sha256(S.query_for_run(config, S.ALL_QUESTIONS, database).encode()).hexdigest() == digest


@pytest.mark.parametrize('alert_id', sorted(APHASIA_TRANSLATIONS))
def test_unapproved_translation_is_still_rejected_even_with_a_saved_name(alert_id):
    synthetic = changed(alert_id, status='draft', set_up=None)
    assert A.map_alert(synthetic, None, '', pinned=alert_id) == (None, f'alert {alert_id} is draft')
    assert A.map_alert(synthetic, BY_ID[alert_id]['platform'], BY_ID[alert_id]['query']) == (None, f'alert {alert_id} is draft')


# ------------------------------------------------------------------ common-core coverage

POLICY = A.load_policy(ROOT)
CORE = ['pubmed', 'scopus', 'psycinfo', 'embase', 'cinahl', 'web_of_science']
SYNTHETIC_DRAFT_GAPS = {('aphasia', 'embase', 'all_questions', 'draft'), ('aphasia', 'cinahl', 'all_questions', 'draft'),
              ('aphasia', 'web_of_science', 'all_questions', 'draft')}


def audit(alerts=REGISTRY, pubmed=None, received=None, today='2026-12-11'):
    configured = {(c, s): 'configured' for c, found in POLICY['pubmed_searches'].items() for s in found}
    return A.coverage_audit(alerts, POLICY, configured if pubmed is None else pubmed, received, today)


def gaps(result):
    return {(c, g['database'], g['strategy'], g['state']) for c, part in result['chapters'].items() for g in part['gaps']}


def changed(alert_id, **fields):
    return [dict(a, **fields) if a['id'] == alert_id else a for a in REGISTRY]


def test_policy_names_the_same_core_databases_and_searches_for_every_chapter():
    import monthly_search
    assert POLICY['core_databases'] == CORE
    assert set(POLICY['pubmed_searches']) == set(POLICY['alert_searches']) == {'aphasia', 'dysphagia', 'practice'} == {a['chapter'] for a in REGISTRY}
    # The policy's PubMed searches are exactly the ones the monthly re-query runs: none unlisted, none unrun.
    assert set(A.pubmed_configured()) == {(c, s) for c, found in POLICY['pubmed_searches'].items() for s in found} \
        == {(q['chapter'], q['strategy']) for q in monthly_search.queries()}
    assert POLICY['pubmed_searches']['aphasia'] == [s['id'] for s in S.question_strategies(S.load_strategies(ROOT))]
    # Every saved-alert search of a chapter is required in every core database, not only where an entry happens to exist.
    for chapter, required in POLICY['alert_searches'].items():
        assert set(required) == {a['strategy'] for a in REGISTRY if a['chapter'] == chapter}


def test_every_chapter_now_has_every_core_database_active():
    result = audit()
    assert gaps(result) == set()                           # every required search is now configured and active
    assert not any(state == 'missing' for *_, state in gaps(result))     # every chapter has a query for every core database
    assert {c: (p['complete'], p['searched'], p['required']) for c, p in result['chapters'].items()} == \
        {'aphasia': (True, 6, 6), 'dysphagia': (True, 6, 6), 'practice': (True, 6, 6)}
    for part in result['chapters'].values():
        assert [d['database'] for d in part['databases']] == CORE and all(d['searches'] for d in part['databases'])
    # Sources outside the core are kept and reported as additional, with their own status.
    extra = {c: sorted((e['database'], e['strategy'], e['state']) for e in p['additional']) for c, p in result['chapters'].items()}
    assert extra == {'aphasia': [], 'dysphagia': [('cdsr', 'stroke_swallowing', 'not_set_up'), ('central', 'stroke_swallowing', 'not_set_up')],
                     'practice': [('medline', 'q1', 'active'), ('medline', 'q2', 'active')]}
    listed = sum(len(d['searches']) for p in result['chapters'].values() for d in p['databases'] if d['database'] != 'pubmed') \
        + sum(len(p['additional']) for p in result['chapters'].values())
    assert listed == len(REGISTRY)                          # no registry entry is dropped from the report


@pytest.mark.parametrize('fields,state', [({'status': 'draft'}, 'draft'), ({'status': 'not_set_up'}, 'not_set_up'),
                                          ({'expires': '2026-12-10'}, 'expired')])
def test_a_core_alert_that_is_not_running_is_never_counted_as_coverage(fields, state):
    result = audit(changed('practice-embase-q1', **fields), received={'practice-embase-q1'})   # an earlier delivery does not fill the gap
    part = result['chapters']['practice']
    assert ('practice', 'embase', 'q1', state) in gaps(result)
    assert (part['complete'], part['searched']) == (False, 5)
    assert next(d for d in part['databases'] if d['database'] == 'embase')['searched'] is False     # q2 alone does not cover Embase
    text = ' '.join(A.coverage_lines(result))
    assert 'Practice: core coverage INCOMPLETE, 5 of 6' in text and f'Embase ({A.STATE_WORDS[state]}: q1)' in text
    assert 'All chapters are searched' not in text


def test_absent_entries_failed_pubmed_and_ambiguous_entries_are_gaps_or_errors():
    without = [a for a in REGISTRY if a['id'] != 'dysphagia-cinahl']
    assert ('dysphagia', 'cinahl', 'stroke_swallowing', 'missing') in gaps(audit(without))
    configured = {(c, s): 'configured' for c, found in POLICY['pubmed_searches'].items() for s in found}
    failed = audit(pubmed={**configured, ('practice', 'q2'): 'failed'})
    assert ('practice', 'pubmed', 'q2', 'failed') in gaps(failed) and failed['chapters']['practice']['searched'] == 5
    del configured[('dysphagia', 'stroke_swallowing')]
    assert ('dysphagia', 'pubmed', 'stroke_swallowing', 'missing') in gaps(audit(pubmed=configured))
    assert ('aphasia', 'pubmed', 'q4_synthesis', 'not_run') in gaps(audit(pubmed={k: 'not_run' for k in configured}))
    with pytest.raises(ValueError, match='Several registry entries'):
        audit(REGISTRY + [dict(BY_ID['practice-scopus-q1'], id='practice-scopus-q1-copy')])
    with pytest.raises(ValueError, match='without a coverage policy'):
        audit(REGISTRY + [dict(BY_ID['practice-scopus-q1'], id='new-chapter-scopus', chapter='neglect')])
    # MEDLINE on EBSCOhost is an additional source: it never stands in for a core database.
    medline_only = [a for a in REGISTRY if not (a['chapter'] == 'practice' and a['database'] == 'cinahl')]
    assert audit(medline_only)['chapters']['practice']['complete'] is False


def test_complete_is_only_said_when_every_chapter_is_and_unconfirmed_alerts_are_named():
    everything = [dict(a, status='active') if a['database'] in CORE else a for a in REGISTRY]
    result = audit(everything, received={'practice-web-of-science-q1'})
    assert all(p['complete'] for p in result['chapters'].values())
    lines = A.coverage_lines(result)
    assert lines[0].startswith('All chapters are searched in every core database (PubMed, Scopus, APA PsycINFO, Embase, CINAHL, Web of Science)')
    core_alerts = sum(a['database'] in CORE for a in REGISTRY)
    assert lines[1] == f'{core_alerts - 1} saved alerts have not delivered yet, so their set-up is unconfirmed.'
    assert {u['alert_id'] for u in result['chapters']['practice']['unconfirmed']} >= {'practice-scopus-q1'} \
        and 'practice-web-of-science-q1' not in {u['alert_id'] for u in result['chapters']['practice']['unconfirmed']}
    # Synthetic unapproved translations must still name every missing Aphasia database.
    synthetic = [dict(a, status='draft', set_up=None) if a['id'] in APHASIA_TRANSLATIONS else a for a in REGISTRY]
    assert gaps(audit(synthetic)) == SYNTHETIC_DRAFT_GAPS
    real = ' '.join(A.coverage_lines(audit(synthetic)))
    assert 'Aphasia: core coverage INCOMPLETE, 3 of 6 core databases searched.' in real
    assert all(f'{name} (draft translation, not validated or saved)' in real for name in ('Embase', 'CINAHL', 'Web of Science'))


def test_history_evidence_reads_the_newest_pubmed_run_and_delivered_alerts_only():
    row = lambda date, status, **extra: dict(database='pubmed', strategy='q1', date=date, status=status, **extra)
    history = {'runs': [
        {'chapters': {'practice': {'searches': [row('2027-01-01T00:00:00+00:00', 'failed'),
                                                {'alert_id': 'practice-scopus-q1', 'database': 'scopus', 'strategy': 'q1', 'status': 'partial'},
                                                {'alert_id': 'practice-embase-q1', 'database': 'embase_com', 'strategy': 'q1', 'status': 'failed'}]}}},
        {'chapters': {'practice': {'searches': [row('2026-12-01T00:00:00+00:00', 'complete')], },
                      'dysphagia': {'searches': [dict(row('2026-12-01T00:00:00+00:00', 'baseline'), strategy='stroke_swallowing')]}}}]}
    ran, received = A.history_evidence(history)
    assert ran == {('practice', 'q1'): 'failed', ('dysphagia', 'stroke_swallowing'): 'connected'}     # an older success does not hide a newer failure
    assert received == {'practice-scopus-q1'}
    assert A.history_evidence({}) == ({}, set())


def tokens(query):
    """Search terms of a query, without field codes, limits or subject headings."""
    text = query.replace("'", '"')
    text = re.sub(r'AND PUBYEAR > \d+|DOCTYPE\(re\)|DT=\(Review\)|\[review\]/lim|(?:PT|ZC|DE|MH) "[^"]+"|"[^"]+"/exp', ' ', text)
    text = re.sub(r'TITLE-ABS-KEY|TS=|:ti,ab,kw|\bTI\b|\bAB\b', ' ', text)
    return {t.strip('"').lower() for t in re.findall(r'"[^"]+"|[^\s()]+', text)} - {'or', 'and', 'not'}


def test_approved_translations_keep_every_scopus_text_term_and_the_open_year_window():
    locked = BY_ID['aphasia-scopus']
    assert locked['status'] == 'active' and len(tokens(locked['query'])) > 150
    for alert in REGISTRY:
        if alert['id'] not in APHASIA_TRANSLATIONS:
            continue
        assert alert['translated_from'] == 'scopus' and BY_ID[f"{alert['chapter']}-scopus"] is locked
        assert tokens(alert['query']) == tokens(locked['query'])           # same concepts and terms; only the syntax differs
        assert alert['query'].count('(') == alert['query'].count(')')
        assert alert['query'].count(' AND ') == locked['query'].count(' AND ') - 1     # the Scopus year limit is applied in the database
        assert alert['set_up'] == '2026-12-11' and alert['years'] == locked['years'] == '2000-'
        assert alert['expires'] == ('2027-12-11' if alert['database'] == 'cinahl' else None)


def test_a_protocol_amendment_can_supply_every_core_database_including_cinahl():
    # Every database needs a string for each question strategy: a partially amended protocol
    # must still fail closed instead of silently omitting a question from the combined search.
    config = {'blocks': {}, 'years': '2000-', 'strategies': [{'id': 'q1', **{db: f'{db} one' for db in CORE}}, {'id': 'q2', **{db: f'{db} two' for db in CORE}}]}
    for database in CORE:
        assert S.query_for_run(config, S.ALL_QUESTIONS, database).startswith(f'(({database} one) OR ({database} two)' if database == 'scopus' else f'({database} one) OR ({database} two)')
    del config['strategies'][1]['cinahl']
    with pytest.raises(KeyError, match='no cinahl query'):
        S.query_for_run(config, S.ALL_QUESTIONS, 'cinahl')
    locked = S.strategy(S.load_strategies(ROOT), S.ALL_QUESTIONS)
    assert [db for db in CORE if locked.get(db)] == CORE


def test_coverage_command_reports_complete_and_synthetic_gaps_without_touching_runs(tmp_path, capsys, monkeypatch):
    assert A.main(['coverage']) == 0 and A.main(['coverage', '--strict']) == 0
    out = capsys.readouterr().out
    assert all(f'{chapter}: complete (6/6 core databases)' in out for chapter in ('aphasia', 'dysphagia', 'practice'))
    assert 'GAP' not in out and re.search(r'\+\s+medline\s+q1\s+active \(additional source\)', out)
    (tmp_path / 'screening').mkdir(); (tmp_path / 'explorer').mkdir()
    synthetic = json.loads((ROOT / A.REGISTRY).read_text())
    synthetic['alerts'] = [dict(a, status='draft', set_up=None) if a['id'] in APHASIA_TRANSLATIONS else a for a in REGISTRY]
    (tmp_path / A.REGISTRY).write_text(json.dumps(synthetic))
    runs = [{'run_id': '1', 'chapters': {'practice': {'searches': [{'database': 'pubmed', 'strategy': 'q1', 'date': '2027-01-01', 'status': 'failed'}]}}}]
    (tmp_path / 'explorer/monthly-search.json').write_text(json.dumps({'runs': runs}))
    result, text = A.coverage_report(tmp_path, publish=True)
    written = json.loads((tmp_path / 'explorer/monthly-search.json').read_text())
    assert written['runs'] == runs and written['coverage'] == result and 'query' not in json.dumps(written['alerts'])
    assert ('practice', 'pubmed', 'q1', 'failed') in gaps(result) and 'PubMed (last run failed: q1)' in text
    assert SYNTHETIC_DRAFT_GAPS <= gaps(result)
    coverage_report = A.coverage_report
    monkeypatch.setattr(A, 'coverage_report', lambda publish=False: coverage_report(tmp_path, publish=publish))
    assert A.main(['coverage', '--strict']) == 1
    assert re.search(r'GAP embase\s+all_questions\s+draft', capsys.readouterr().out)


def test_registry_holds_no_private_address():
    text = (ROOT / A.REGISTRY).read_text()
    assert '/rss/' not in text and 'ebsco.com/' not in text
    assert not re.search(r'[\w.+-]+@[\w-]+\.[\w.]+', text)
    ebsco = {a['id']: a['expires'] for a in REGISTRY if a['platform'] == 'ebscohost' and a['status'] == 'active'}
    assert ebsco.pop('aphasia-cinahl') == '2027-12-11'
    assert set(ebsco.values()) == {'2027-12-10'}
    assert all('query' not in a for a in A.public_registry(REGISTRY))


def test_new_cinahl_alert_keeps_its_own_renewal_date():
    def cinahl_state(chapter, today):
        result = audit(today=today)
        database = next(d for d in result['chapters'][chapter]['databases'] if d['database'] == 'cinahl')
        return [cell['state'] for cell in database['searches']]
    # The later Aphasia setup does not extend any pre-existing annual EBSCO alert.
    assert cinahl_state('aphasia', '2027-12-11') == ['active']
    assert cinahl_state('dysphagia', '2027-12-11') == ['expired']
    assert cinahl_state('practice', '2027-12-11') == ['expired', 'expired']
    assert cinahl_state('aphasia', '2027-12-12') == ['expired']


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


def test_different_surnames_never_agree_through_a_shared_given_name():
    agree = lambda a, b: A.surnames_agree({'authors': [a]}, {'authors': [b]})
    assert agree('John Smith', 'John Palazzo') is False            # the given name is not a family name
    assert agree('Smith, John', 'Palazzo, John') is False
    assert agree('John Smith', 'Palazzo J') is False
    assert A.surnames_agree({'authors': ['John Smith']}, {'first_author': 'John'}) is False
    assert agree('Smith J', 'Smithson J') is False                 # a shared prefix of letters is not a shared name
    assert agree('Wei Zhang', 'Wei Chen') is False
    # Family name first without a comma: accepted only when the given name confirms the reading.
    assert agree('Zhang Wei', 'Wei Zhang') is True
    assert agree('John Smith', 'Smith JA') is True and agree('John Smith', 'Smith, Jonathan') is True
    assert agree('Berg A', 'van der Berg A') is True and A.surnames_agree({'first_author': 'Smith J'}, {'authors': ['Smith, John']}) is True


def test_accessions_are_compared_within_their_database_only():
    assert A.accession_keys({'accession': '2-s2.0-85000000001', 'accession_database': 'scopus'}) == {'scopus:2-s2.0-85000000001'}
    assert A.accession_keys({'accession': 'WOS:001234567800001'}) == {'web_of_science:wos:001234567800001'}     # the shape names the database
    assert A.accession_keys({'accession': 'L2030000001', 'accession_database': 'embase'}) == {'embase:l2030000001'}
    assert A.accession_keys({'accession': '180000001', 'accession_database': 'cinahl'}) != A.accession_keys({'accession': '180000001', 'accession_database': 'medline'})
    assert A.accession_keys({'accession': '180000001'}) == set()                                               # no namespace, no key
    assert A.accession_keys({'accessions': ['scopus:2-s2.0-1', 'embase:L1']}) == {'scopus:2-s2.0-1', 'embase:l1'}
    assert A.title_key('Афазия после инсульта') == A.title_key('АФАЗИЯ  после инсульта!') != '' and S.norm_title('Афазия после инсульта') == ''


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
    assert A.map_alert(changed(draft['id'], status='draft'), 'web_of_science', draft['query']) == (None, 'alert aphasia-web-of-science is draft')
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


# The Web of Science alert email received for "Stroke KB Practice q1" on 10 December 2026, as
# its text arrived: no blank lines, the count line repeated under the record, and a link to the
# result list (not to the record) at the end.
WOS_DEC10 = """Web of Science\tClarivate Logo
Greetings! You have a saved search alert.
View this record
Your search, (TS=(aphasi* OR dysphasi*) AND TS=(qualitative OR interview* OR "focus group*" OR ethnograph* OR phenomenolog* OR "grounded theory" OR "thematic analys*" OR "content analys*" OR "mixed method*" OR "action research" OR "participatory research" OR "lived experience*" OR perspective* OR experience* OR perception* OR preference* OR attitude* OR opinion* OR view* OR hope* OR wish* OR "patient report*" OR "self report*") AND TS=("living well" OR "living successfully" OR "successful living" OR "personal recovery" OR recovery OR meaningful* OR "quality of life" OR wellbeing OR "well-being" OR "well being" OR participat* OR "everyday life" OR "daily life" OR "life role*" OR identity OR adjust* OR adapt* OR coping OR autonomy OR independence OR relationship* OR friend* OR "social support" OR "social inclusion" OR "return to work" OR "return to employment" OR "self management" OR "self efficacy" OR goal* OR priorit* OR need* OR "life satisfaction" OR "emotional wellbeing" OR "emotional well-being")) has 1 new record since Dec 10th 2026.
Showing 1 of the 1
THE RIGHT OF OLDER PERSONS TO CONSENT TO HEALTHCARE SERVICES: SELECTED LEGAL ISSUES
Medycyna Pracy-workers Health And Safety
This review examines the legal validity of consent to healthcare services given by older patients, with particular emphasis on cognitive impairment, the patient's actual capacity to make healthcare decisions, and the protection of pat...
Showing 1 of the 1
https://www.webofscience.com/wos/woscc/summary/bec2d36a-ed0f-4a99-907a-37c37f1c826d-01d98f7753/relevance/1
"""
WOS_DEC10_SNIPPET = ("This review examines the legal validity of consent to healthcare services given by older patients, with particular emphasis on "
                     "cognitive impairment, the patient's actual capacity to make healthcare decisions, and the protection of pat...")


def test_web_of_science_email_of_10_december_verbatim():
    raw = make_email('Web of Science Alerts <noreply@clarivate.com>', 'Web of Science Alert', WOS_DEC10, message_id='<wos-dec10@clarivate.test>')
    message = A.read_message(raw)
    text = '\n'.join([message['subject'], *message['texts']])
    alert, reason = A.map_alert(REGISTRY, A.platform_of(message['sender'], text), text)
    assert reason is None and alert['id'] == 'practice-web-of-science-q1'           # by the query the email quotes
    assert A.map_alert(REGISTRY, A.platform_of('', WOS_DEC10), WOS_DEC10)[0]['id'] == 'practice-web-of-science-q1'   # a forward: platform from the text
    for body in (WOS_DEC10, message['texts'][0]):                                    # as sent, and as read back from the message
        records, expected, truncated = A.parse_wos(body)
        assert (len(records), expected, truncated) == (1, 1, False)
        record = records[0]
        assert record['title'] == 'THE RIGHT OF OLDER PERSONS TO CONSENT TO HEALTHCARE SERVICES: SELECTED LEGAL ISSUES'
        assert record['journal'] == 'Medycyna Pracy-workers Health And Safety'
        assert record['abstract'] == WOS_DEC10_SNIPPET and record['abstract'].endswith('the protection of pat...')
        assert 'Showing' not in json.dumps(record) and record['abstract_truncated'] is True
        assert record['source_url'] == '' and 'summary' not in json.dumps(record)    # the list address is not this record's address
        assert not record['authors'] and record['year'] is None and not record['doi'] and 'accession' not in record
    staged = A.stage(A.parse_wos(WOS_DEC10)[0][0], alert, 'd' * 32, 1, '2026-12-10T05:00:00.000Z', False)
    assert staged['journal'] == 'Medycyna Pracy-workers Health And Safety' and 'source_url' not in staged['sources'][0]
    assert staged['chapter'] == 'practice' and staged['sources'][0]['search'] == 'monthly-alert-web_of_science-q1-dddddddddddd'


def test_a_snippet_is_never_taken_for_the_journal():
    # A record with no journal line: the second line is snippet text. It must stay private.
    lines = ['Greetings! You have a saved search alert.', 'Your search has 2 new records.', 'Showing 2 of the 2', '',
             'First synthetic title without a journal line', 'Synthetic snippet that was cut off after a few words of the abstr...', '',
             'Second synthetic title, with a complete one-sentence snippet', 'We interviewed twelve people with aphasia about their daily life.', '',
             'Showing 2 of the 2']
    records, expected, truncated = A.parse_wos('\n'.join(lines))
    assert (len(records), expected, truncated) == (2, 2, False)
    assert [r['journal'] for r in records] == ['', '']
    assert records[0]['abstract'] == lines[5] and records[1]['abstract'] == lines[8]
    for text in (lines[5], lines[8], 'Background: synthetic words', 'x' * 161, 'Synthetic words …'):
        assert A.snippet_like(text)
    for name in ('Medycyna Pracy-workers Health And Safety', 'INTERNATIONAL JOURNAL OF LANGUAGE & COMMUNICATION DISORDERS', 'Aphasiology',
                 'Journal of speech, language, and hearing research : JSLHR', 'Journal of Synthetic Studies, 2026, 1(2), pp. 10-20', ''):
        assert not A.snippet_like(name)
    # Whatever a parser decided, staging keeps snippet text out of the published journal field.
    alert = BY_ID['practice-web-of-science-q1']
    staged = A.stage(dict(title='T', journal=lines[5], abstract=''), alert, 'e' * 32, 1, '2026-12-10T05:00:00.000Z', False)
    assert staged['journal'] == '' and staged['abstract'] == lines[5] and staged['abstract_truncated'] is True
    # Three lines per record without blank lines are regrouped only when every block has the
    # title / journal / snippet shape; otherwise nothing is guessed and the alert is partial.
    packed = ['Showing 2 of the 2', 'Synthetic title number one for the packed layout', 'BRAIN', 'Snippet one ...',
              'Synthetic title number two for the packed layout', 'STROKE', 'Snippet two ...', 'Showing 2 of the 2']
    records, _, truncated = A.parse_wos('Your search has 2 new records.\n' + '\n'.join(packed))
    assert [(r['title'], r['journal']) for r in records] == [(packed[1], 'BRAIN'), (packed[4], 'STROKE')] and truncated is False
    shifted = packed[:2] + ['Snippet one ...', 'BRAIN'] + packed[4:]
    records, _, truncated = A.parse_wos('Your search has 2 new records.\n' + '\n'.join(shifted))
    assert len(records) == 1 and truncated is True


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


def test_malformed_or_incomplete_exports_are_never_complete_with_no_records():
    # Not empty, yet no record can be read: refused, never "0 records, complete".
    for raw, name in [(b'<html><body>Session expired</body></html>', 'scopus.ris'), (b'TI  - A title outside any record\nER  - \n', 'export.ris'),
                      (b'TI  - No PMID line\nAB  - Text\n', 'pubmed.nbib'), (b'', 'empty.ris'), (b'  \n', 'blank.nbib'),
                      (b'Title,Authors\n', 'header-only.csv'), (b'Title,Authors\n,"Brown A."\n', 'titleless.csv'),
                      (b'TY  - JOUR\nAU  - Brown, Alex\nER  - \n', 'titleless.ris')]:
        with pytest.raises(ValueError):
            A.parse_export(raw, name)
    # Some rows usable, some not: partial, with the rejected rows counted in the total.
    ris = RIS + 'TY  - JOUR\nAU  - Nobody, N\nER  - \n' + 'TI  - A record that lost its TY line\nAU  - Lost, L\nER  - \n'
    rows, total, partial = A.parse_export(ris.encode(), 'export.ris')
    assert (len(rows), total, partial) == (2, 4, True) and A.read_export(ris.encode(), 'export.ris')[1] == 2
    nbib = 'PMID- 40000001\nTI  - NBIB synthetic record\n\nTI  - A block without its PMID line\nAB  - Text.\n\nPMID- 40000003\nAB  - No title.\n'
    assert [len(A.parse_export(nbib.encode(), 'pubmed.nbib')[0]), *A.parse_export(nbib.encode(), 'pubmed.nbib')[1:]] == [1, 3, True]
    csv_text = 'Title,Authors\n"CSV synthetic record","Brown A."\n,"Green S."\n,\n'
    assert [len(A.parse_export(csv_text.encode(), 'scopus.csv')[0]), *A.parse_export(csv_text.encode(), 'scopus.csv')[1:]] == [1, 2, True]
    # An attachment with rejected rows makes the alert partial, not complete.
    attached = A.read_message(make_email('EBSCOhost <ephost@epnet.com>', 'Alert', 'No listing here.', attachments=[('results.ris', ris.encode())]))
    assert [len(A.parse_email('ebscohost', attached)[0]), *A.parse_email('ebscohost', attached)[1:]] == [2, 4, True]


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
    # The index gives another PMID for this DOI: it may be another paper, so nothing is taken from it.
    out = A.enrich(record, no_network, [provider('europe_pmc', [other, hit])])
    assert out == dict(record, identifier_conflict=True, enrichment='europe_pmc')
    bare = dict(record, journal='', year=None, authors=[], abstract='')
    assert A.enrich(bare, no_network, [provider('europe_pmc', [hit])]) == dict(bare, identifier_conflict=True, enrichment='europe_pmc')
    # Another index that agrees with the vendor is still used; the conflicting one still gives nothing.
    agreeing = dict(hit, pmid='111', abstract='The whole abstract.', year=2019, authors=['Brown, Alex'], journals=['Synthetic Journal'])
    out = A.enrich(bare, no_network, [provider('europe_pmc', [hit]), provider('crossref', [agreeing])])
    assert out['identifier_conflict'] is True and (out['doi'], out['pmid']) == ('10.1000/a', '111')
    assert (out['abstract'], out['abstract_source'], out['year'], out['authors'], out['journal']) == ('The whole abstract.', 'crossref', 2019, ['Brown, Alex'], 'Synthetic Journal')
    # Two indexes that disagree with each other about the PMID: neither is believed.
    silent = dict(bare, pmid='')
    out = A.enrich(silent, no_network, [provider('europe_pmc', [dict(hit, abstract='')]), provider('crossref', [agreeing])])
    assert out == dict(silent, identifier_conflict=True, enrichment='europe_pmc+crossref')
    assert A.enrich(silent, no_network, [provider('europe_pmc', [dict(hit, pmid='7'), dict(hit, pmid='8')])]) == dict(silent, identifier_conflict=True, enrichment='europe_pmc')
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
    # A vendor PMID that the title match contradicts: no abstract, authors, year or identifier is copied.
    out = A.enrich(dict(record, pmid='999'), no_network, [provider('europe_pmc', [match])])
    assert out == dict(record, pmid='999', identifier_conflict=True, enrichment='europe_pmc')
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
    registry = changed('aphasia-cinahl', status='draft', set_up=None)
    store = Store()
    store.put(A.FEEDS, {'practice-medline-q1': FEED, 'practice-cinahl-q1': FEED + 'b', 'aphasia-cinahl': FEED + 'c', 'practice-psycinfo-q1': FEED + 'd'})
    def feed_get(url):
        if url == FEED: return RSS.encode()
        if url == FEED + 'b': return RSS_EMPTY.replace('MEDLINE', 'CINAHL').encode()
        if url == FEED + 'd': raise OSError(f'cannot reach {url}')
        raise AssertionError('a draft alert feed must not be fetched')
    summary = run_collect(tmp_path, store, registry=registry, feed_get=feed_get)
    assert (summary['processed'], summary['records'], summary['failed']) == (1, 2, 2)
    assert {i['alert']: i['disposition'] for i in summary['items']} == {'aphasia-cinahl': 'failed', 'practice-medline-q1': 'feed', 'practice-psycinfo-q1': 'failed'}
    assert summary['searches'][0]['via'] == 'rss' and summary['searches'][0]['hits'] is None
    written = ''.join(p.read_text() for p in (tmp_path / 'out').iterdir()) + capsys.readouterr().out
    assert '/rss/' not in written and FEED not in written
    # Until archive records the items, a retry stages the same batch; afterwards nothing is new.
    assert run_collect(tmp_path, store, registry=registry, feed_get=feed_get)['searches'][0]['batch'] == summary['searches'][0]['batch']
    (tmp_path / 'out/alerts-report.json').write_text(json.dumps(summary))
    A.archive(tmp_path / 'out', store)
    assert len(store.get(A.LEDGER)['feeds']['practice-medline-q1']['seen']) == 2
    assert run_collect(tmp_path, store, registry=registry, feed_get=feed_get)['processed'] == 0
    # A feed whose title names another saved alert is refused.
    wrong = Store(); wrong.put(A.FEEDS, {'practice-cinahl-q1': FEED})
    refused = run_collect(tmp_path, wrong, feed_get=lambda url: RSS.encode())
    assert refused['records'] == 0 and refused['items'][0]['reason'] == 'feed title names a different saved alert'
    assert A.fetch_feed.__name__ and pytest.raises(ValueError, A.fetch_feed, 'https://example.test/rss/abc')


def raw_alert(received, body=WOS_TEXT, message_id=None, subject='Web of Science Alert - Stroke KB Practice q1'):
    """An alert as it sits in the inbox, with the transport headers of one particular route."""
    head = [f'Received: from {received}', 'From: Web of Science Alerts <noreply@clarivate.com>', 'To: alerts@example.test', f'Subject: {subject}']
    head += [f'Message-ID: {message_id}'] if message_id else []
    return ('\r\n'.join(head + ['Content-Type: text/plain; charset=utf-8', '', body.replace('\n', '\r\n')])).encode()


def test_alert_without_a_message_id_is_recognised_by_its_content(tmp_path):
    store = Store()
    first = store.deliver(raw_alert('mx1.vendor.test by route-a; Thu, 10 Dec 2026 05:00:00 +0000'))
    second = store.deliver(raw_alert('outlook.example.test by route-b; Thu, 10 Dec 2026 05:07:00 +0000'), received='2026-12-10T05:07:00.000Z')
    assert first != second                                       # different bytes: the Received headers differ
    message = A.read_message(store.data[f'{A.INBOX}{first}.eml'])
    assert message['message_id'] == '' and A.content_key(message) == A.content_key(A.read_message(store.data[f'{A.INBOX}{second}.eml']))
    summary = run_collect(tmp_path, store)
    assert (summary['pending'], summary['processed'], summary['records']) == (2, 1, 3)
    kept, repeat = summary['items']
    assert kept['id'] == first and kept['message_key'].startswith('content:') and repeat == dict(id=second, kind='email', disposition='archive', duplicate=True, reason='message already processed')
    A.archive(tmp_path / 'out', store, run_id='90')
    assert kept['message_key'] in store.get(A.LEDGER)['messages']
    # A third copy by yet another route, after the first was filed: the ledger knows it by its content.
    store.deliver(raw_alert('relay.example.test by route-c; Fri, 11 Dec 2026 01:00:00 +0000'), received='2026-12-11T01:00:00.000Z')
    assert (lambda s: (s['processed'], s['items'][0].get('duplicate')))(run_collect(tmp_path, store)) == (0, True)
    # A forward that gave the alert a new Message-ID is the same alert; another alert is not.
    store.deliver(raw_alert('relay.example.test by route-d', message_id='<new-id@outlook.test>', subject='FW: Web of Science Alert - Stroke KB Practice q1'), received='2026-12-11T02:00:00.000Z')
    assert run_collect(tmp_path, store)['processed'] == 0
    other = WOS_TEXT.replace(WOS_TITLES[0], 'A different synthetic title sent in the following alert email')
    store.deliver(raw_alert('mx1.vendor.test by route-a; Thu, 17 Dec 2026 05:00:00 +0000', body=other), received='2026-12-17T05:00:00.000Z')
    assert run_collect(tmp_path, store)['processed'] == 1


def test_inbox_is_processed_in_the_order_messages_were_received(tmp_path):
    store, ids = Store(), {}
    for day in ('2026-12-12', '2026-12-10', '2026-12-11'):       # stored out of order; the bucket lists by hash
        body = WOS_TEXT.replace(WOS_TITLES[0], f'A synthetic title that only the alert of {day} contains')
        ids[day] = store.deliver(wos_email_with(body, f'<wos-{day}@clarivate.test>'), received=f'{day}T05:00:00.000Z')
    assert sorted(ids.values()) != [ids[d] for d in sorted(ids)]  # hash order is not arrival order
    summary = run_collect(tmp_path, store)
    assert [i['id'] for i in summary['items']] == [ids[d] for d in sorted(ids)]
    assert [s['date'][:10] for s in summary['searches']] == sorted(ids)
    # The same alert twice: the copy received first is delivered, whatever its hash.
    early, late = Store(), Store()
    for box, (a, b) in ((early, ('2026-12-10', '2026-12-11')), (late, ('2026-12-11', '2026-12-10'))):
        one = box.deliver(wos_email_with(WOS_TEXT + '\nroute one', '<same@clarivate.test>'), received=f'{a}T05:00:00.000Z')
        two = box.deliver(wos_email_with(WOS_TEXT + '\nroute two', '<same@clarivate.test>'), received=f'{b}T05:00:00.000Z')
        delivered = [i['id'] for i in run_collect(tmp_path, box)['items'] if not i.get('duplicate')]
        assert delivered == [one if a < b else two]


def wos_email_with(text, message_id):
    return make_email('Web of Science Alerts <noreply@clarivate.com>', 'Web of Science Alert - Stroke KB Practice q1', text, message_id=message_id)


TOKEN_FEED = 'https://search.ebscohost.com/alerts/get.aspx?sid=0123456789abcdef&vid=1&token=ZXhhbXBsZS1zZWNyZXQtdG9rZW4'   # stands in for a feed address with no /rss/ in it


def test_feed_address_without_rss_in_its_path_never_leaves_the_private_bucket(tmp_path, capsys):
    assert '/rss/' not in TOKEN_FEED
    item = '<item><title>%s</title><link>%s</link><guid>%s</guid><description>%s</description></item>'
    feed = ('<?xml version="1.0"?><rss version="2.0"><channel><title>Stroke KB Practice q1 - MEDLINE</title><link>%s</link>' % TOKEN_FEED.replace('&', '&amp;')
            + item % ('Feed record whose link is the feed itself', TOKEN_FEED.replace('&', '&amp;'), 'g1', 'Abstract: Synthetic abstract.')
            + item % ('Feed record that quotes the address ' + TOKEN_FEED.replace('&', '&amp;'), 'https://research.ebsco.com/linkprocessor/plink?id=two', 'g2',
                      'Source: Synthetic Journal; 2026, Vol. 3. Abstract: See ' + TOKEN_FEED.replace('&', '&amp;'))
            + '</channel></rss>')
    store = Store()
    summary = A.collect(tmp_path / 'out', store, REGISTRY, get=lambda url: (_ for _ in ()).throw(OSError('offline')), feed_get=lambda url: feed.encode(),
                        environ={'ALERT_RSS_FEEDS': json.dumps({'practice-medline-q1': TOKEN_FEED})}, pause=0)
    assert (summary['processed'], summary['records']) == (1, 2)
    written = ''.join(p.read_text() for p in (tmp_path / 'out').iterdir()) + capsys.readouterr().out
    for secret in (TOKEN_FEED, 'ZXhhbXBsZS1zZWNyZXQtdG9rZW4', '0123456789abcdef', 'get.aspx'):
        assert secret not in written
    staged = json.loads((tmp_path / 'out/alert-candidates.json').read_text())
    assert 'source_url' not in staged[0]['sources'][0] and staged[1]['sources'][0]['source_url'] == 'https://research.ebsco.com/linkprocessor/plink?id=two'
    assert staged[1]['title'] == 'Feed record that quotes the address ' + A.WITHHELD
    # The redactor knows every spelling of a configured address, not a path pattern.
    clean = A.redactor([TOKEN_FEED])
    for spelling in (TOKEN_FEED, TOKEN_FEED.upper(), quote(TOKEN_FEED, safe=''), TOKEN_FEED.split('://')[1], 'x token=ZXhhbXBsZS1zZWNyZXQtdG9rZW4 y'):
        assert 'ZXhhbXBsZS1zZWNyZXQtdG9rZW4'.lower() not in clean(spelling).lower() and A.WITHHELD in clean(spelling)
    assert clean('https://research.ebsco.com/linkprocessor/plink?id=two') == 'https://research.ebsco.com/linkprocessor/plink?id=two'
    assert A.redactor()('read https://research.ebsco.com/rss/abc and https://search.ebscohost.com/x/feed.aspx?a=b') == f'read {A.WITHHELD} and {A.WITHHELD}'


def test_feed_that_names_a_draft_or_another_alert_is_refused(tmp_path):
    registry = changed('aphasia-cinahl', status='draft', set_up=None)
    draft = next(a for a in registry if a['id'] == 'aphasia-cinahl')
    assert draft['status'] == 'draft' and A.map_alert(registry, 'ebscohost', draft['name']) == (None, 'alert aphasia-cinahl is draft')
    def feed(title, description=''):
        return RSS.replace('<title>Stroke KB Practice q1 - MEDLINE</title>', f'<title>{title}</title><description>{description}</description>').encode()
    def refused(configured, raw):
        store = Store(); store.put(A.FEEDS, {configured: FEED})
        summary = run_collect(tmp_path, store, registry=registry, feed_get=lambda url: raw)
        return summary['records'], summary['items'][0]['disposition'], summary['items'][0].get('reason')
    # The configured id is an active alert, but the feed itself is the draft Aphasia CINAHL alert.
    assert refused('practice-cinahl-q1', feed(draft['name'])) == (0, 'failed', 'feed title names a different saved alert: alert aphasia-cinahl is draft')
    # ...also when it says so only through the query in its description.
    assert refused('practice-cinahl-q1', feed('EBSCOhost alert', draft['query'].replace('&', '&amp;').replace('<', '&lt;')))[:2] == (0, 'failed')
    assert refused('practice-cinahl-q1', feed('Stroke KB Practice q1 - MEDLINE')) == (0, 'failed', 'feed title names a different saved alert')
    # Name and query that point to different alerts: conflicting signals are refused.
    conflicting = refused('practice-cinahl-q1', feed('Stroke KB Practice q1 - CINAHL', BY_ID['practice-psycinfo-q2']['query'].replace('&', '&amp;').replace('<', '&lt;')))
    assert conflicting == (0, 'failed', 'feed channel: ' + A.CONFLICT)
    # A feed that names its configured alert, names it among others, or says nothing recognisable, is read.
    for title in ('Stroke KB Practice q1 - CINAHL', 'Stroke KB Practice q1', 'EBSCOhost search alert'):
        assert refused('practice-cinahl-q1', feed(title))[:2] == (2, 'feed')


def test_enrichment_comes_before_the_publication_window(tmp_path):
    # A title-only Dysphagia alert record whose year (1995) only the open index knows.
    old, new = 'Swallowing after stroke: a synthetic cohort from the nineties', 'Swallowing after stroke: a synthetic cohort from this decade'
    text = '\n'.join(['Your saved search, "Stroke KB Dysphagia pilot v0.2", has 2 new records.', '', 'Showing 2 of the 2', '', old, 'DYSPHAGIA', 'Snippet ...', '',
                      new, 'DYSPHAGIA', 'Snippet ...', '', 'View all new records'])
    store = Store()
    store.deliver(make_email('Web of Science Alerts <noreply@clarivate.com>', 'Web of Science Alert', text, message_id='<dys@clarivate.test>'))
    def get(url):
        if 'europepmc' not in url: raise OSError('offline')
        title, year, doi = (old, '1995', '10.1000/old') if 'nineties' in url else (new, '2026', '10.1000/new')
        return json.dumps({'resultList': {'result': [{'source': 'MED', 'id': year, 'pmid': year, 'doi': doi, 'title': title, 'pubYear': year,
                           'journalInfo': {'journal': {'title': 'Dysphagia'}}, 'abstractText': 'Whole abstract.'}]}}).encode()
    summary = run_collect(tmp_path, store, get=get)
    row = summary['searches'][0]
    assert (row['alert_id'], row['retrieved'], row['new_unique'], row['outside_window']) == ('dysphagia-web-of-science', 2, 1, 1)
    staged = json.loads((tmp_path / 'out/alert-candidates.json').read_text())
    assert [(r['title'], r['year'], r['doi']) for r in staged] == [(new, 2026, '10.1000/new')] and summary['records'] == 1
    assert staged[0]['sources'][0]['record'] == '2'              # the record keeps its place in the alert


def test_import_and_release_round_trip(tmp_path):
    store, export = Store(), tmp_path / 'scopus_full.ris'
    export.write_text(RIS)
    with pytest.raises(SystemExit):
        A.import_export('aphasia-embase', export, store, changed('aphasia-embase', status='draft'))  # drafts are never imported
    assert A.import_export('dysphagia-scopus', export, store, REGISTRY, dry_run=True) and not store.data
    inbox_id = A.import_export('dysphagia-scopus', export, store, REGISTRY, expected_total=2)
    assert store.data[f'{A.INBOX}{inbox_id}.export'] == RIS.encode() and store.get(f'{A.INBOX}{inbox_id}.json')['alert_id'] == 'dysphagia-scopus'
    # The alert is part of the key: the same file for another alert is another delivery.
    assert inbox_id == hashlib.sha256(b'dysphagia-scopus:' + RIS.encode()).hexdigest()[:32] != hashlib.sha256(RIS.encode()).hexdigest()[:32]
    assert store.get(f'{A.INBOX}{inbox_id}.json')['raw_sha256'] == hashlib.sha256(RIS.encode()).hexdigest()
    assert A.import_export('dysphagia-embase', export, store, REGISTRY, dry_run=True) != inbox_id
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


def test_same_export_for_two_alerts_and_exports_with_rejected_rows(tmp_path):
    store, export = Store(), tmp_path / 'full.ris'
    export.write_text(RIS)
    one = A.import_export('practice-scopus-q1', export, store, REGISTRY)
    two = A.import_export('practice-scopus-q2', export, store, REGISTRY)
    assert one != two
    summary = run_collect(tmp_path, store)
    assert sorted(s['alert_id'] for s in summary['searches']) == ['practice-scopus-q1', 'practice-scopus-q2'] and summary['records'] == 4
    A.archive(tmp_path / 'out', store, run_id='91')
    assert {'export:' + one, 'export:' + two} <= set(store.get(A.LEDGER)['messages'])
    # A file that cannot be read is refused at upload; one with unusable rows is delivered as partial.
    broken = tmp_path / 'broken.ris'; broken.write_text('<html>Session expired</html>')
    with pytest.raises(SystemExit):
        A.import_export('practice-scopus-q1', broken, store, REGISTRY)
    assert not store.keys(A.INBOX)
    holed = tmp_path / 'holed.ris'; holed.write_text(RIS + 'TY  - JOUR\nAU  - Nobody, N\nER  - \n')
    A.import_export('practice-embase-q1', holed, store, REGISTRY)
    row = run_collect(tmp_path, store)['searches'][0]
    assert (row['via'], row['status'], row['truncated'], row['retrieved'], row['hits'], row['rejected_rows']) == ('export', 'partial', True, 2, 3, 1)
    # A damaged file that reached the inbox is quarantined, never delivered as "nothing new".
    bad = Store(); bad.data[f'{A.INBOX}bad.export'] = b'TI  - Outside any record\n'
    bad.put(f'{A.INBOX}bad.json', dict(id='bad', kind='export', format='ris', alert_id='practice-scopus-q1', filename='x.ris', received_at='2026-12-10T05:00:00Z'))
    summary = run_collect(tmp_path, bad)
    assert (summary['processed'], summary['quarantined'], summary['items'][0]['reason']) == (0, 1, 'unreadable: ValueError')


# ------------------------------------------------------------------ vendor notices and status

EBSCO_SENDER, WOS_SENDER = 'EBSCOhost <ephost@epnet.com>', 'Web of Science Alerts <noreply@clarivate.com>'
# Layout of the vendors' own mail about a saved alert; names are the registry's, text is synthetic.
NOTICES = [
    (EBSCO_SENDER, 'EBSCO search alert creation notification',
     'A search alert has been created for Stroke KB Practice q2 - CINAHL.\nFrequency: Once a month\nResults format: Brief',
     'vendor alert creation notification', 'practice-cinahl-q2'),
    # One notice naming two saved alerts: no single alert, and still not quarantined.
    (EBSCO_SENDER, 'EBSCO Search Alert Modification Notification',
     'The search alert\nStroke KB Practice q1 - MEDLINE\nStroke KB Practice q2 - MEDLINE\nhas been modified.',
     'vendor alert modification notification', None),
    (EBSCO_SENDER, 'EBSCO search alert expiration notification',
     'Your search alert will expire on 10 December 2027: Stroke KB Dysphagia pilot v0.2 - CINAHL. Renew it in EBSCOhost.',
     'vendor alert expiry notification', 'dysphagia-cinahl'),
    (EBSCO_SENDER, 'EBSCOhost alert', 'The alert Stroke KB Practice q1 - PsycINFO has been renewed for one year.',
     'vendor alert renewal notification', 'practice-psycinfo-q1'),
    (WOS_SENDER, 'Web of Science Alert - confirming your subscription!',
     'Greetings! You have been subscribed to an alert.\nA colleague has signed you up to receive a Saved search alert named "Stroke KB Practice q1".',
     'vendor subscription confirmation', 'practice-web-of-science-q1'),
    (WOS_SENDER, 'Web of Science Alert - confirming your unsubscription', 'You have been unsubscribed from the alert "Stroke KB Practice q2".',
     'vendor unsubscription confirmation', 'practice-web-of-science-q2'),
    ('Scopus <alerts@scopus.com>', 'Scopus: your search alert', 'Your search alert "Stroke KB Dysphagia pilot v0.2" has been created. It runs monthly.',
     'vendor alert creation notification', 'dysphagia-scopus'),
    ('Embase <embase-alerts@elsevier.com>', 'Embase email alert updated', 'Your Embase email alert "Stroke KB Practice q2" has been modified.',
     'vendor alert modification notification', 'practice-embase-q2'),
    # No saved alert named at all (a setup notice for an alert not in the registry).
    ('Embase <embase-alerts@elsevier.com>', 'Embase email alert', 'Your Embase email alert "Something else" will expire in 30 days.',
     'vendor alert expiry notification', None),
]


@pytest.mark.parametrize('sender,subject,body,reason,alert_id', NOTICES)
def test_vendor_notices_are_filed_without_a_search_record(tmp_path, monkeypatch, sender, subject, body, reason, alert_id):
    message = A.read_message(make_email(sender, subject, body))
    assert A.administrative_notice(message, A.platform_of(message['sender'], subject + '\n' + body)) == reason
    # A forward loses the vendor's address: the subject still names the alert system.
    if 'EBSCO' in subject or 'Web of Science' in subject:
        assert A.administrative_notice(dict(message, sender='someone@example.test'), None) == reason
    monkeypatch.setattr(A, 'parse_email', lambda *a: pytest.fail('a notice must not be parsed as results'))
    monkeypatch.setattr(A, 'stage', lambda *a, **k: pytest.fail('a notice must not stage records'))
    store = Store()
    inbox_id = store.deliver(make_email(sender, subject, body, message_id='<notice@vendor.test>'))
    summary = run_collect(tmp_path, store)
    assert (summary['pending'], summary['processed'], summary['records'], summary['quarantined'], summary['failed'], summary['administrative']) == (1, 0, 0, 0, 0, 1)
    assert summary['searches'] == [] and summary['truncated'] == [] and json.loads((tmp_path / 'out/alert-candidates.json').read_text()) == []
    item = summary['items'][0]
    assert (item['disposition'], item['administrative'], item['reason'], item.get('alert')) == ('archive', True, reason, alert_id)
    text = (tmp_path / 'out/alerts-summary.txt').read_text()
    assert '0 delivered, 0 records staged, 0 quarantined, 0 feeds failed, 1 administrative.' in text and reason in text

    assert A.archive(tmp_path / 'out', store, run_id='99') == 1
    assert not store.keys(A.INBOX) and not store.keys(A.QUARANTINE) and f'{A.ARCHIVE}{inbox_id}.eml' in store.data
    filed = store.get(A.LEDGER)['messages']
    assert filed['<notice@vendor.test>'] == filed[item['content_key']] and filed['<notice@vendor.test>']['alert'] == alert_id
    # The same notice arriving again is a duplicate, still without a search record.
    store.deliver(make_email(sender, subject, body, message_id='<notice@vendor.test>') + b'\n')
    again = run_collect(tmp_path, store)
    assert (again['processed'], again['administrative'], again['items'][0]['duplicate']) == (0, 0, True)
    assert 'administrative' not in (tmp_path / 'out/alerts-summary.txt').read_text()


def test_result_alerts_are_never_taken_for_vendor_notices(tmp_path):
    def notice(sender, subject, body, attachments=()):
        message = A.read_message(make_email(sender, subject, body, attachments=attachments))
        return A.administrative_notice(message, A.platform_of(message['sender'], subject + '\n' + body))
    created = 'A search alert has been created for Stroke KB Practice q2 - CINAHL.'
    subject = 'EBSCO search alert creation notification'
    assert notice(EBSCO_SENDER, subject, created) == 'vendor alert creation notification'
    # Any sign of a result wins over the wording of a notice, whatever the subject says.
    for marker in ('0 new results', 'No new records since your last alert.', 'no results were found', 'Showing 25 of 40 results', 'has 1 new record',
                   '3 new articles', 'Results: 2', '1. A numbered synthetic title about aphasia', 'Title: A labelled synthetic title',
                   'https://research.ebsco.com/linkprocessor/plink?id=abc'):
        assert notice(EBSCO_SENDER, subject, created + '\n' + marker) == '', marker
    for name in ('results.ris', 'pubmed.nbib', 'export.csv'):
        assert notice(EBSCO_SENDER, subject, created, attachments=[(name, RIS.encode())]) == '', name
    # Real result layouts, complete, empty and cut off.
    wos = 'Web of Science Alert - Stroke KB Practice q1'
    empty = 'Greetings! You have a saved search alert.\n\nYour saved search, "Stroke KB Practice q1", has 0 new records since your last alert.'
    cut = WOS_TEXT.replace('has 3 new records', 'has 47 new records').replace('Showing 3 of the 3', 'Showing 3 of the 47')
    for sender, title, body in ((WOS_SENDER, wos, WOS_TEXT), (WOS_SENDER, wos, empty), (WOS_SENDER, wos, cut), (WOS_SENDER, wos, WOS_DEC10),
                                (EBSCO_SENDER, 'EBSCOhost alert', EBSCO_TEXT), ('Scopus <alerts@scopus.com>', 'Scopus alert', scopus_text(25, 40)),
                                ('Scopus <alerts@scopus.com>', 'Scopus alert', 'Your search alert called "Stroke KB Practice q1" has found 0 new results.')):
        assert notice(sender, title, body) == ''
    # Notice wording alone is not enough: an unknown sender, or ordinary mail from a vendor.
    assert notice('someone@example.test', 'Hello', created) == ''
    assert notice('news@clarivate.com', 'Product news', 'Nothing about a saved search.') == ''
    assert notice(EBSCO_SENDER, 'EBSCOhost alert', 'Stroke KB Practice q2 - CINAHL\nA layout nobody has seen before.') == ''

    # End to end: a 0-hit alert, a cut-off alert and a notice in one run. Only the notice is set aside.
    store = Store()
    store.deliver(make_email(WOS_SENDER, wos, empty, message_id='<zero@clarivate.test>'), received='2026-12-10T05:00:00.000Z')
    store.deliver(make_email(WOS_SENDER, 'Web of Science Alert - Stroke KB Practice q2', cut.replace('Practice q1', 'Practice q2'), message_id='<cut@clarivate.test>'),
                  received='2026-12-10T06:00:00.000Z')
    store.deliver(make_email(WOS_SENDER, 'Web of Science Alert - confirming your subscription!',
                             'Greetings! You have been subscribed to an alert named "Stroke KB Practice q1".', message_id='<confirm@clarivate.test>'),
                  received='2026-12-10T07:00:00.000Z')
    summary = run_collect(tmp_path, store)
    assert (summary['pending'], summary['processed'], summary['administrative'], summary['quarantined']) == (3, 2, 1, 0)
    assert [(s['alert_id'], s['status'], s['hits'], s['retrieved']) for s in summary['searches']] == \
        [('practice-web-of-science-q1', 'complete', 0, 0), ('practice-web-of-science-q2', 'partial', 47, 3)]
    assert summary['truncated'] == ['practice-web-of-science-q2']
    assert [bool(i.get('administrative')) for i in summary['items']] == [False, False, True]


def test_review_regressions_notices_wrappers_and_archive_order(tmp_path, monkeypatch):
    def notice(sender, subject, body, attachments=()):
        message = A.read_message(make_email(sender, subject, body, attachments=attachments))
        return A.administrative_notice(message, A.platform_of(message['sender'], subject + '\n' + body))

    # Scopus zero-hit with expiry footer -> NOT administrative.
    scopus_sender = 'Scopus <alerts@scopus.com>'
    scopus_zero = 'Your search alert "Stroke KB Practice q1".\nFound 0\n\nManage your alert before your account will expire.'
    assert notice(scopus_sender, 'Scopus alert', scopus_zero) == ''

    # Embase unnumbered result with creation footer -> NOT administrative.
    embase_sender = 'Embase <embase-alerts@elsevier.com>'
    embase_res = 'Your Embase email alert "Stroke KB Practice q2": 12 results.\n\nA stroke communication paper\nSmith J\nAphasiology 2026\n\nManage your alert: your account has been created.'
    assert notice(embase_sender, 'Embase alert', embase_res) == ''

    # Scopus "was successfully created" with an inline PNG logo -> archived as creation notification.
    scopus_created = 'Your search alert "Stroke KB Dysphagia pilot v0.2" was successfully created.'
    assert notice(scopus_sender, 'Scopus alert', scopus_created, attachments=[('logo.png', b'\x89PNG\r\n')]) == 'vendor alert creation notification'

    # Outer forwarded .eml with sibling .ris attachment -> .ris preserved and vetoes administrative notice.
    inner = EmailMessage()
    inner['From'], inner['To'], inner['Subject'] = EBSCO_SENDER, 'u@uq.edu.au', 'EBSCO search alert creation notification'
    inner.set_content('A search alert has been created for Stroke KB Practice q2 - CINAHL.')
    wrapper = EmailMessage()
    wrapper['From'], wrapper['To'], wrapper['Subject'] = 'researcher@uq.edu.au', 'alerts@example.test', 'Fwd: alert'
    wrapper.set_content('Forwarding export.')
    wrapper.add_attachment(inner.as_bytes(), maintype='message', subtype='rfc822', filename='alert.eml')
    wrapper.add_attachment(b'TY  - JOUR\nTI  - Aphasia study\nER  - \n', maintype='application', subtype='octet-stream', filename='results.ris')
    parsed_wrapper = A.read_message(wrapper.as_bytes())
    assert [name for name, _ in parsed_wrapper['attachments']] == ['results.ris']
    assert A.administrative_notice(parsed_wrapper, 'ebscohost') == ''

    # Ledger put failure in archive() leaves INBOX objects intact.
    store = Store()
    inbox_id = store.deliver(make_email(WOS_SENDER, 'Web of Science Alert - confirming your subscription!',
                                        'Greetings! You have been subscribed to an alert named "Stroke KB Practice q1".', message_id='<keep@clarivate.test>'))
    run_collect(tmp_path, store)
    real_put = store.put
    def fail_ledger(key, value):
        if key == A.LEDGER:
            raise RuntimeError('simulated ledger write failure')
        return real_put(key, value)
    monkeypatch.setattr(store, 'put', fail_ledger)
    with pytest.raises(RuntimeError, match='simulated ledger write failure'):
        A.archive(tmp_path / 'out', store, run_id='100')
    assert f'{A.INBOX}{inbox_id}.eml' in store.data and f'{A.INBOX}{inbox_id}.json' in store.data


def test_status_reports_storage_without_feed_addresses_or_message_text(tmp_path, capsys, monkeypatch):
    secret = 'https://research.ebsco.com/alerts/feed?token=' + 'k' * 40     # not even shaped like a feed address
    store = Store()
    store.put(A.FEEDS, {'practice-medline-q2': FEED, 'aphasia-cinahl': secret})
    waiting = store.deliver(make_email(EBSCO_SENDER, 'EBSCO search alert creation notification', 'PRIVATE BODY TEXT ' + secret),
                            header_from=EBSCO_SENDER, subject='EBSCO search alert creation notification', auth={'dkim': 'pass', 'spf': 'pass'},
                            auth_results='PRIVATE HEADER', envelope_from='bounce@epnet.com')
    held = store.deliver(make_email('news@clarivate.com', 'Product news', 'PRIVATE BODY TEXT', message_id='<held@x.test>'), trust='quarantine',
                         header_from='news@clarivate.com', subject='Product news quoting ' + secret, quarantine_reason='no saved alert matches this message')
    for suffix in ('.eml', '.json'):
        store.data[f'{A.QUARANTINE}{held}{suffix}'] = store.data.pop(f'{A.INBOX}{held}{suffix}')
    filed = {}
    for day in range(1, 6):                                   # five filed alerts; only the newest are shown
        raw = make_email(WOS_SENDER, f'Web of Science Alert - filed {day}', 'PRIVATE BODY TEXT', message_id=f'<filed-{day}@clarivate.test>')
        inbox_id = store.deliver(raw, received=f'2026-11-0{day}T05:00:00.000Z', header_from=WOS_SENDER, subject=f'Web of Science Alert - filed {day}')
        for suffix in ('.eml', '.json'):
            store.data[f'{A.ARCHIVE}{inbox_id}{suffix}'] = store.data.pop(f'{A.INBOX}{inbox_id}{suffix}')
        filed[f'<filed-{day}@clarivate.test>'] = dict(inbox_id=inbox_id, alert='practice-web-of-science-q1', run=str(day), processed_at=f'2026-11-0{day}T06:00:00+00:00')
        filed['content:' + str(day)] = filed[f'<filed-{day}@clarivate.test>']
    store.put(A.LEDGER, dict(messages=filed, updated='2026-11-05T06:00:00+00:00',
                             feeds={'practice-medline-q2': {'seen': ['a', 'b'], 'last_delivery': '2026-12-01T00:00:00+00:00'}}))
    before, read = dict(store.data), []
    call, get = store.call, store.get
    monkeypatch.setattr(store, 'call', lambda method, key='', *a, **k: read.append(key) or call(method, key, *a, **k))
    monkeypatch.setattr(store, 'get', lambda key, default=None: read.append(key) or get(key, default))

    report = A.status_report(store, recent=2)
    assert store.data == before and all(key.endswith('.json') for key in read)        # read-only; no raw message is fetched
    assert sum(key.startswith(A.ARCHIVE) for key in read) == 2                         # only the envelopes that are shown
    assert (report['inbox']['count'], report['quarantine']['count'], report['archive']['count'], report['ledger']['messages']) == (1, 1, 5, 10)
    assert report['feeds']['configured'] == ['aphasia-cinahl', 'practice-medline-q2']
    assert report['feeds']['deliveries'] == {'practice-medline-q2': {'last_delivery': '2026-12-01T00:00:00+00:00', 'seen': 2}}
    assert report['inbox']['items'] == [dict(id=waiting, received_at='2026-12-10T05:00:00.000Z', header_from=EBSCO_SENDER, trust='vendor',
                                             auth={'dkim': 'pass', 'spf': 'pass'}, subject='EBSCO search alert creation notification')]
    assert report['quarantine']['items'][0]['quarantine_reason'] == 'no saved alert matches this message'
    assert [(row['subject'], row['run'], row['alert']) for row in report['archive']['recent']] == \
        [('Web of Science Alert - filed 4', '4', 'practice-web-of-science-q1'), ('Web of Science Alert - filed 5', '5', 'practice-web-of-science-q1')]
    assert A.status_report(store, recent=0)['archive'] == dict(count=5, recent=[])

    text = '\n'.join(A.status_lines(report, REGISTRY))
    assert 'inbox: 1 | quarantine: 1 | archive: 5 | ledger messages: 10' in text
    assert "configured RSS feeds (2): ['aphasia-cinahl', 'practice-medline-q2']" in text
    assert '- practice-medline-q2: configured, alert active, last delivery 2026-12-01T00:00:00+00:00, 2 records seen' in text
    assert f'- {waiting} | 2026-12-10T05:00:00.000Z | from {EBSCO_SENDER} | trust=vendor | auth={{"dkim": "pass", "spf": "pass"}} | subject: EBSCO search alert creation notification' in text
    assert 'quarantine reason: no saved alert matches this message' in text and 'Archive, most recent 2:' in text

    # The command prints the same thing and nothing private, whatever an envelope quotes.
    monkeypatch.setattr(A, 'storage', lambda: store)
    assert A.main(['status', '--recent', '2']) == 0
    printed = capsys.readouterr().out
    assert 'inbox: 1 | quarantine: 1' in printed and store.data == before
    for output in (json.dumps(report), text, printed):
        assert 'https://' not in output and 'k' * 40 not in output and 'x' * 40 not in output
        assert 'PRIVATE' not in output and 'bounce@epnet.com' not in output and A.WITHHELD in output
    empty = A.status_lines(A.status_report(Store()))
    assert 'inbox: 0 | quarantine: 0 | archive: 0 | ledger messages: 0 (updated never)' in empty[1] and empty[-3:] == ['Inbox: none', 'Quarantine: none', 'Archive, most recent 0: none']
