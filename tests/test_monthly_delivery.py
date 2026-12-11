import json
import re
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import monthly_delivery as m
import screening as S

def row(pmid, **kwargs):
    return dict(id='old',pmid=pmid,title='Title '+pmid,authors=['Author A'],year=2026,sources=[{'strategy':'q1','database':'pubmed'}],**kwargs)

def test_duplicate_existing_decision_and_conflicting_ids_are_preserved():
    old=row('1',doi='10.1/a',screening=[{'decision':'exclude'}])
    results,added=m.merge([old],[row('1',doi='10.1/a'),row('2',doi='10.1/a')],'practice','42','2027-01-01')
    assert results[0]==old
    assert len(added)==1 and added[0]['pmid']=='2'
    assert 'screening' not in added[0]

def test_delivery_retry_counts_only_new_papers_and_keeps_abstracts_private(tmp_path):
    (tmp_path/'screening').mkdir();S.save_candidates([dict(row('1'),id='C0001',screening=[{'decision':'exclude'}])],tmp_path)
    out=tmp_path/'out';out.mkdir()
    incoming=[dict(row(p),chapter=c,abstract='Private abstract') for c in m.BUCKETS for p in ('1','2')]
    m.write(out/'candidates.json',incoming)
    m.write(out/'report.json',[{'chapter':c,'database':'pubmed','strategy':'q1','new_unique':2,'date':'2026-12-31T23:00:00+00:00','status':'complete'} for c in m.BUCKETS])
    stores={b:{'screening/records.json':{'chunks':['records-000.json']},'screening/records-000.json':[row('1')]} for b in m.BUCKETS.values()}
    class Store:
        def __init__(self,b):self.data=stores[b]
        def get(self,k,default=None):return self.data.get(k,default)
        def put(self,k,v):self.data[k]=v
    first=m.deliver(out,'42',tmp_path,Store);again=m.deliver(out,'42',tmp_path,Store)
    assert first==again and first['added']==3 and first['month']=='2027-01'
    assert len(m.read(tmp_path/'explorer/monthly-search.json',{})['runs'])==1
    public=m.read(tmp_path/'screening/monthly-candidates.json',[])
    assert len(public)==1 and 'abstract' not in public[0]
    assert S.load_candidates(tmp_path)[0]['screening']==[{'decision':'exclude'}]
    # Applying a decision to the ordinary register takes precedence over the discovery overlay.
    loaded=S.load_candidates(tmp_path);loaded[1]['screening']=[{'decision':'include'}];S.save_candidates(loaded,tmp_path)
    assert len(S.load_candidates(tmp_path))==2
    assert S.load_candidates(tmp_path)[1]['screening']==[{'decision':'include'}]

def test_monthly_candidate_survives_queue_cap(monkeypatch,tmp_path):
    import publish_portal as P
    import screen as SC
    rows=[dict(id='C1',stage='awaiting_ta'),dict(id='C2',stage='awaiting_ta',pmid='2',discovered_at='2027-01-01')]
    monkeypatch.setattr(SC,'load_abstracts',lambda:{})
    monkeypatch.setattr(P.S,'collect',lambda root:dict(candidates=rows,searches=[],reasons={},stageLabels={}))
    monkeypatch.setattr(P.S,'load_candidates',lambda root:rows)
    monkeypatch.setattr(P.S,'load_strategies',lambda:{})
    monkeypatch.setattr(SC,'rank_order',lambda *a: (['C1','C2'],{}))
    m.write(tmp_path/'screening/monthly-private.json',[{'pmid':'2','abstract':'Private source text'}])
    bundle=P.screening_bundle(tmp_path,ta_limit=1)
    assert [r['id'] for r in bundle['candidates']]==['C2']
    assert bundle['candidates'][0]['abstract']=='Private source text'


def test_zero_new_records_does_not_add_full_query_hits_to_coverage():
    before = S.prisma_counts([], [{'database':'pubmed','retrieved':100,'hits':100}])
    after = S.prisma_counts([], [{'database':'pubmed','retrieved':100,'hits':100},
                                {'database':'pubmed','retrieved':0,'hits':4502}])
    assert before == after
    # Older imports without an explicit retrieved count still use recorded hits.
    fallback = S.prisma_counts([], [{'database':'pubmed','hits':100}])
    assert before == fallback


# ---------------------------------------------------------------- all-source delivery

import copy
import hashlib
import pytest
import monthly_alerts as A

DATE = '2026-12-31T23:00:00+00:00'

class Bucket:
    """In-memory private buckets, one per chapter, with an existing register for the non-Git chapters."""
    stores = {}
    def __init__(self, name): self.data = self.stores.setdefault(name, {})
    def get(self, key, default=None): return copy.deepcopy(self.data.get(key, default))
    def put(self, key, value): self.data[key] = copy.deepcopy(value)

@pytest.fixture
def buckets():
    Bucket.stores = {b: {'screening/records.json': {'chunks': ['records-000.json']}, 'screening/records-000.json': []} for b in m.BUCKETS.values()}
    return Bucket.stores

def alert_row(title, chapter='practice', database='scopus', batch='b' * 32, **kwargs):
    native = {'practice': {'embase': 'embase_com'}}.get(chapter, {}).get(database, database)
    source = dict(database=native, strategy='q1', search=f'monthly-alert-{database}-q1-{batch[:12]}', file=f'alerts/{database}/{batch[:12]}',
                  record='1', date=DATE, alert_name='Stroke KB Practice q1', truncated=False)
    return dict(dict(chapter=chapter, title=title, authors=[], first_author='', year=None, doi='', pmid='', journal='', abstract='', sources=[source]), **kwargs)

def stage_alerts(out, rows, pending=1, **extra):
    out.mkdir(parents=True, exist_ok=True)
    searches = {}
    for r in rows:
        s = r['sources'][0]
        searches.setdefault(s['search'], dict(chapter=r['chapter'], database=s['search'].split('-')[2], chapter_database=s['database'], strategy=s['strategy'],
            alert_id='practice-scopus-q1', alert_name=s['alert_name'], query='saved query', date=DATE, id=s['search'], status='partial' if s['truncated'] else 'complete',
            truncated=s['truncated'], hits=None, retrieved=0, new_unique=0))
        searches[s['search']]['retrieved'] += 1; searches[s['search']]['new_unique'] += 1
    m.write(out / 'alert-candidates.json', rows)
    m.write(out / 'alerts-report.json', dict(collected_at=DATE, pending=pending, processed=len(searches), records=len(rows), quarantined=0, failed=0,
                                             truncated=sorted({s['alert_id'] for s in searches.values() if s['truncated']}), searches=list(searches.values()), items=[], **extra))

LONG = 'Communication partner training for families after stroke: a synthetic title'

def test_matches_normalises_surnames_and_allows_title_only_records():
    full = dict(title=LONG, year=2026, authors=['Smith, John', 'Jones, K'])
    assert m.matches(full, dict(title=LONG.upper() + '.', year='2026', first_author='Smith', authors='Smith J, Jones K'))
    assert m.matches(full, dict(title=LONG, year=2026, authors=['John Smith']))
    assert not m.matches(full, dict(title=LONG, year=2026, authors=['Palazzo F']))
    assert not m.matches(full, dict(title=LONG, year=2025, authors=['Smith J']))
    assert m.matches(dict(title=LONG, year=2026, authors=['van der Berg A']), dict(title=LONG, year=2026, first_author='van', authors='van der Berg A'))
    # A title-only alert record matches when nothing contradicts it and the title is long enough.
    assert m.matches(dict(title=LONG), full) and m.matches(full, dict(title=LONG, year=2026))
    assert not m.matches(dict(title='Aphasia after stroke'), dict(title='Aphasia after stroke', year=2026, authors=['Smith J']))
    assert m.matches(dict(title='Aphasia after stroke', year=2026, authors=['Smith J']), dict(title='Aphasia after stroke', year=2026, first_author='Smith'))
    # Identifiers decide first; an empty or missing identifier is never a match or a conflict.
    assert m.matches(dict(title='A', doi='https://doi.org/10.1/X'), dict(title='B', doi='10.1/x'))
    assert not m.matches(dict(title=LONG, doi='10.1/x'), dict(title=LONG, doi='10.1/y'))
    assert not m.matches(dict(title=LONG, pmid='1', doi='10.1/x'), dict(title=LONG, pmid='2', doi='10.1/x'))
    assert not m.matches(dict(title='', pmid=None, doi=None), dict(title='', pmid=None, doi=None))

def test_identities_are_deterministic_for_every_database():
    sha = lambda key: hashlib.sha256(key.encode()).hexdigest()[:16]
    rows = [alert_row('PubMed synthetic record', pmid='123', doi='10.1/a'), alert_row('DOI synthetic record', doi='10.1/B'),
            alert_row('Accession synthetic record', accession='WOS:0001', accession_database='web_of_science'),
            alert_row('Title-only synthetic record', year=2026, authors=['van der Berg, Anna'])]
    for chapter, prefix in (('practice', 'PLE-'), ('dysphagia', 'DYS-')):
        _, added = m.merge([], copy.deepcopy(rows), chapter, '9', DATE)
        assert [r['id'] for r in added] == [prefix + sha('monthly:pubmed:123'), prefix + sha('monthly:doi:10.1/b'), prefix + sha('monthly:web_of_science:WOS:0001'),
                                            prefix + sha('monthly:title:titleonlysyntheticrecord|2026|vanderberg')]
        assert all(re.fullmatch(prefix + '[a-f0-9]{16}', r['id']) and 'chapter' not in r for r in added)
    # A different paper already holding that id: salted re-hash, flagged for a person.
    holder = dict(id='PLE-' + sha('monthly:doi:10.1/b'), title='Unrelated holder of the id', doi='10.9/z')
    _, added = m.merge([holder], [alert_row('DOI synthetic record', doi='10.1/b')], 'practice', '9', DATE)
    assert added[0]['id'] == 'PLE-' + sha('monthly:doi:10.1/b#1') and added[0]['identity_conflict'] is True
    _, added = m.merge([dict(id='C0007', title='Existing')], [alert_row('New for aphasia', chapter='aphasia')], 'aphasia', '9', DATE)
    assert added[0]['id'] == 'C0008'

def test_batch_duplicates_collapse_and_rematched_monthly_records_gain_sources_only():
    pubmed = dict(row('5', doi='10.1/five', abstract='PubMed abstract.'), title=LONG, chapter='practice')
    scopus = alert_row(LONG, doi='10.1/FIVE', abstract='Scopus abstract, longer than the PubMed one.', abstract_source='alert:scopus', journal='Synthetic Journal')
    embase = alert_row(LONG, database='embase', batch='e' * 32)                      # title only
    result, added = m.merge([], [scopus, pubmed, embase], 'practice', '10', DATE)
    assert len(added) == 1
    one = added[0]
    assert [s['database'] for s in one['sources']] == ['scopus', 'pubmed', 'embase_com']
    assert one['sources'][1]['search'] == 'monthly-10-q1' and one['sources'][1]['file'] == 'pubmed/monthly/10' and one['sources'][1]['record'] == '5'
    assert one['pmid'] == '5' and one['journal'] == 'Synthetic Journal' and one['first_author'] == 'Author' and one['authors'] == ['Author A']
    assert (one['abstract'], one['abstract_source']) == ('PubMed abstract.', 'pubmed')            # the open abstract is preferred
    # A later alert for the same paper adds provenance; the decision on it is untouched.
    one['screening'] = [{'decision': 'include'}]
    later = alert_row(LONG, database='web_of_science', batch='w' * 32, abstract='Another licensed abstract')
    result, added = m.merge(result, [later, copy.deepcopy(later)], 'practice', '11', DATE)
    assert added == [] and len(result) == 1 and len(one['sources']) == 4 and one['sources'][3]['file'] == 'alerts/web_of_science/wwwwwwwwwwww'
    assert one['screening'] == [{'decision': 'include'}] and one['abstract'] == 'PubMed abstract.' and one['discovery_run'] == '10'
    m.merge(result, [later], 'practice', '12', DATE)
    assert len(one['sources']) == 4                                                              # the same batch again adds nothing

def test_alert_only_delivery_shapes_privacy_and_coverage(tmp_path, buckets):
    (tmp_path / 'screening').mkdir(); S.save_candidates([], tmp_path)
    out = tmp_path / 'out'
    rows = [alert_row(LONG, chapter='aphasia', authors=['Smith, John', 'Jones, Kate'], first_author='Smith', year=2026, doi='10.1/x',
                      abstract='Licensed abstract text.', abstract_source='alert:scopus'),
            alert_row('A second synthetic alert record for practice', abstract='Open abstract.', abstract_source='europe_pmc', journal='J')]
    rows[0]['sources'][0].update(strategy='q4_synthesis', search='monthly-alert-scopus-q4_synthesis-bbbbbbbbbbbb', truncated=True, source_url='https://www.scopus.com/record/1')
    stage_alerts(out, rows)
    summary = m.deliver(out, '200', tmp_path, Bucket, kind='alerts')
    assert summary['kind'] == 'alerts' and summary['added'] == 2 and summary['alerts']['truncated'] == ['Stroke KB Practice q1']
    # Public overlay: authors as the register's string, first_author kept, abstract absent.
    public = m.read(tmp_path / 'screening/monthly-candidates.json', [])
    assert public[0]['authors'] == 'Smith, John, Jones, Kate' and public[0]['first_author'] == 'Smith' and 'abstract' not in public[0] and public[0]['id'] == 'C0001'
    # Shared candidates file: authors as a list; the complete copy is also stored privately.
    shared = m.read(out / 'screening-candidates.json', [])
    assert [set(r) >= {'id', 'chapter', 'title', 'authors', 'first_author', 'year', 'doi', 'pmid', 'journal', 'abstract', 'sources', 'discovered_at', 'discovery_run'} for r in shared] == [True, True]
    assert shared[0]['authors'] == ['Smith, John', 'Jones, Kate'] and shared[0]['abstract'] == 'Licensed abstract text.' and shared[1]['pmid'] == '' and shared[1]['doi'] == ''
    assert shared[0]['sources'][0]['source_url'] == 'https://www.scopus.com/record/1' and shared[0]['sources'][0]['truncated'] is True
    assert buckets[m.PRIVATE_BUCKET]['monthly/runs/200/screening-candidates.json'] == shared
    assert buckets['stroke-kb-practice-private']['monthly/records.json'][0]['authors'] == []
    # Aphasia search record: the true database, the strategy's evidence targets absent here (no protocol in tmp), partial noted.
    searches = m.read(tmp_path / 'screening/monthly-searches.json', [])
    assert [(s['id'], s['database'], s['retrieved']) for s in searches] == [('monthly-alert-scopus-q4_synthesis-bbbbbbbbbbbb', 'scopus', 1)] and 'partial' in searches[0]['notes']
    history = m.read(tmp_path / 'explorer/monthly-search.json', {})
    assert {a['id'] for a in history['alerts']} >= {'aphasia-scopus', 'aphasia-embase'} and 'query' not in history['alerts'][0]
    assert buckets['stroke-kb-practice-private']['monthly/progress.json'] == {'records': 1, 'added': 1}
    # Before upload: everything that is not a PubMed abstract is withheld, and stray raw files are removed.
    (out / 'stray.eml').write_text('raw message'); (out / 'note.txt').write_text('feed https://research.ebsco.com/rss/secret-id was read')
    assert m.sanitize(out) >= 3
    cleaned = m.read(out / 'screening-candidates.json', [])
    assert [(r['abstract'], r.get('abstract_withheld')) for r in cleaned] == [('', True), ('', True)]
    assert not (out / 'stray.eml').exists() and 'secret-id' not in (out / 'note.txt').read_text()
    assert 'Licensed abstract' not in ''.join(p.read_text() for p in out.iterdir())
    assert buckets[m.PRIVATE_BUCKET]['monthly/runs/200/screening-candidates.json'][0]['abstract'] == 'Licensed abstract text.'

def test_sanitize_keeps_pubmed_abstracts(tmp_path):
    m.write(tmp_path / 'candidates.json', [dict(row('1'), abstract='PubMed text'), dict(row('2'), abstract='Marked', abstract_source='pubmed'),
                                           dict(alert_row('T'), abstract='Vendor text'), dict(row('3'), abstract='Mixed', abstract_source='alert:embase')])
    m.write(tmp_path / 'alerts-report.json', {'items': [{'id': 'x', 'message_key': '<private@host>'}]})
    m.sanitize(tmp_path)
    assert [r['abstract'] for r in m.read(tmp_path / 'candidates.json', [])] == ['PubMed text', 'Marked', '', '']
    assert m.read(tmp_path / 'alerts-report.json', {}) == {'items': [{'id': 'x'}]}
    assert m.sanitize(tmp_path) == 0

def test_alerts_mode_with_nothing_pending_changes_nothing(tmp_path, buckets):
    out = tmp_path / 'out'; stage_alerts(out, [], pending=0)
    before = copy.deepcopy(buckets)
    assert m.deliver(out, '300', tmp_path, Bucket, kind='alerts') is None
    assert buckets == before and not (tmp_path / 'explorer').exists() and not (tmp_path / 'screening').exists()
    assert m.deliver(tmp_path / 'missing', '301', tmp_path, Bucket, kind='alerts') is None

def test_alerts_mode_with_only_notices_or_duplicates_adds_no_run_and_changes_no_tracked_file(tmp_path, buckets):
    (tmp_path / 'screening').mkdir(); S.save_candidates([], tmp_path)
    out = tmp_path / 'out'; stage_alerts(out, [alert_row(LONG)])
    assert m.deliver(out, '310', tmp_path, Bucket, kind='alerts')['added'] == 1          # an earlier, ordinary delivery
    tracked = [tmp_path / 'explorer/monthly-search.json', tmp_path / 'screening/monthly-searches.json', tmp_path / 'screening/monthly-candidates.json']
    assert all(path.exists() for path in tracked)
    committed, stored = [path.read_bytes() for path in tracked], copy.deepcopy(buckets)

    # Ten vendor notices and a duplicate were pending: nothing to record, the mail is still filed.
    quiet = tmp_path / 'quiet'
    items = [dict(id=f'n{i}', kind='email', disposition='archive', administrative=True, reason='vendor alert creation notification') for i in range(10)]
    stage_alerts(quiet, [], pending=11, administrative=10)
    report = m.read(quiet / 'alerts-report.json', {}); report['items'] = items + [dict(id='d', kind='email', disposition='archive', duplicate=True)]
    m.write(quiet / 'alerts-report.json', report)
    assert m.deliver(quiet, '311', tmp_path, Bucket, kind='alerts') is None
    assert [path.read_bytes() for path in tracked] == committed and buckets == stored
    assert [run['run_id'] for run in m.read(tracked[0], {})['runs']] == ['310']
    assert m.read(quiet / 'screening-candidates.json', None) == [] and not (quiet / 'delivery.json').exists()
    note = (quiet / 'summary.txt').read_text()
    assert 'no search results to deliver' in note and '10 administrative vendor notices' in note and 'No coverage entry' in note
    assert m.read(quiet / 'alerts-report.json', {})['items'] == report['items']                   # `archive` still files them

    # A quarantined message, a failed feed or a real search keeps the full delivery, so it is seen.
    for number, problem in enumerate((dict(quarantined=1), dict(failed=1))):
        loud = tmp_path / f'loud{number}'; stage_alerts(loud, [], pending=11, administrative=10)
        m.write(loud / 'alerts-report.json', dict(m.read(loud / 'alerts-report.json', {}), **problem))
        summary = m.deliver(loud, f'32{number}', tmp_path, Bucket, kind='alerts')
        assert summary is not None and m.read(tracked[0], {})['runs'][0]['run_id'] == f'32{number}'
        assert f'{problem.get("quarantined", 0)} quarantined; {problem.get("failed", 0)} feeds failed' in (loud / 'summary.txt').read_text()
    # So do records an earlier run stored without its commit reaching main.
    stranded = tmp_path / 'stranded'; stage_alerts(stranded, [alert_row('Another synthetic title that is long enough to be matched safely', batch='c' * 32)])
    m.deliver(stranded, '330', tmp_path, Bucket, kind='alerts')
    history = m.read(tracked[0], {}); history['runs'] = [run for run in history['runs'] if run['run_id'] != '330']; m.write(tracked[0], history)
    again = tmp_path / 'again'; stage_alerts(again, [], pending=10, administrative=10)
    assert m.unpublished(tmp_path, Bucket) == 1 and m.deliver(again, '331', tmp_path, Bucket, kind='alerts') is not None
    # A full (first-of-month) run always records its PubMed searches, notices or not.
    full = tmp_path / 'full'; stage_alerts(full, [], pending=10, administrative=10)
    assert m.deliver(full, '340', tmp_path, Bucket, kind='full') is not None

def test_full_and_alert_runs_share_history_and_pdf_counts_attach(tmp_path, buckets):
    (tmp_path / 'screening').mkdir(); S.save_candidates([], tmp_path)
    full = tmp_path / 'full'; full.mkdir()
    m.write(full / 'candidates.json', [dict(row('7'), chapter='dysphagia', abstract='PubMed abstract')])
    m.write(full / 'report.json', [{'chapter': c, 'database': 'pubmed', 'strategy': 'q1', 'query': 'q', 'new_unique': 1, 'hits': 9, 'date': DATE, 'status': 'complete'} for c in m.BUCKETS])
    assert m.deliver(full, '400', tmp_path, Bucket)['kind'] == 'full'
    alerts = tmp_path / 'alerts'; stage_alerts(alerts, [alert_row('Dysphagia synthetic alert record with a long title', chapter='dysphagia')])
    # The same alert batch delivered by two runs (archiving failed once) is one search record.
    for run in ('401', '402'):
        m.deliver(alerts, run, tmp_path, Bucket, kind='alerts')
    history = m.read(tmp_path / 'explorer/monthly-search.json', {})
    assert [(r['run_id'], r['kind'], r['added']) for r in history['runs']] == [('402', 'alerts', 0), ('401', 'alerts', 1), ('400', 'full', 1)]
    assert buckets['dysphagia-kb-private']['monthly/progress.json'] == {'records': 2, 'added': 2}
    assert [s['id'] for s in m.read(tmp_path / 'screening/monthly-searches.json', [])] == ['monthly-400-q1']
    # PDF counts from the open-access collector attach to their run only.
    pdf = tmp_path / 'pdf-summary.json'
    m.write(pdf, {'updated': '2027-01-01T00:10:00+00:00', 'chapters': {c: {'attempted': 1, 'available': int(c == 'dysphagia'), 'not_found': int(c != 'dysphagia'), 'retry': 0, 'excluded': 0} for c in m.BUCKETS},
                  'records': {'DYS-x': {'chapter': 'dysphagia', 'status': 'available', 'provider': 'pmc', 'licence': 'cc-by', 'version': 'publishedVersion'}}})
    assert m.attach_pdf_summary(pdf, '401', tmp_path) is True and m.attach_pdf_summary(pdf, '401', tmp_path) is False
    assert m.attach_pdf_summary(pdf, 'no-such-run', tmp_path) is False and m.attach_pdf_summary(tmp_path / 'absent.json', '401', tmp_path) is False
    history = m.read(tmp_path / 'explorer/monthly-search.json', {})
    assert history['runs'][1]['chapters']['dysphagia']['pdf'] == {'attempted': 1, 'available': 1, 'not_found': 0, 'retry': 0, 'excluded': 0}
    assert 'pdf' not in history['runs'][0]['chapters']['dysphagia'] and 'records' not in json.dumps(history['runs'][1]['chapters']['dysphagia']['pdf'])
    # Re-delivering the run keeps the counts already attached.
    m.deliver(alerts, '401', tmp_path, Bucket, kind='alerts')
    assert m.read(tmp_path / 'explorer/monthly-search.json', {})['runs'][0]['chapters']['dysphagia']['pdf']['available'] == 1

def test_delivery_names_every_unsearched_core_database_in_its_scope_and_on_coverage(tmp_path, buckets):
    import monthly_alerts as A
    policy = A.load_policy(m.ROOT)
    (tmp_path / 'screening').mkdir(); S.save_candidates([], tmp_path)
    # Keep the failure-path fixture independent of the live v7 registry, now fully active.
    registry = json.loads((m.ROOT / A.REGISTRY).read_text())
    for alert in registry['alerts']:
        if alert['id'] in {'aphasia-embase', 'aphasia-cinahl', 'aphasia-web-of-science'}:
            alert.update(status='draft', set_up=None)
    m.write(tmp_path / A.REGISTRY, registry)
    full = tmp_path / 'full'; full.mkdir(); m.write(full / 'candidates.json', [])
    report = [{'chapter': c, 'database': 'pubmed', 'strategy': s, 'query': 'q', 'new_unique': 0, 'hits': 1, 'date': DATE, 'status': 'complete'}
              for c, found in policy['pubmed_searches'].items() for s in found]
    report[-1]['status'] = 'failed'                                               # practice q2 failed this month
    m.write(full / 'report.json', report)
    summary = m.deliver(full, '500', tmp_path, Bucket)
    history = m.read(tmp_path / 'explorer/monthly-search.json', {})
    coverage = history['coverage']
    assert {c: (p['complete'], p['searched']) for c, p in coverage['chapters'].items()} == {'aphasia': (False, 3), 'dysphagia': (True, 6), 'practice': (False, 5)}
    assert {(g['database'], g['state']) for g in coverage['chapters']['aphasia']['gaps']} == {('embase', 'draft'), ('cinahl', 'draft'), ('web_of_science', 'draft')}
    assert coverage['chapters']['practice']['gaps'] == [{'database': 'pubmed', 'strategy': 'q2', 'state': 'failed'}]
    assert coverage['chapters']['dysphagia']['unconfirmed'] and 'query' not in json.dumps(coverage)     # active, but nothing has arrived yet
    # The scope sentence travels with the run: Coverage, delivery.json, summary.txt and the email all read it.
    for scope in (summary['scope'], history['runs'][0]['scope'], m.read(full / 'delivery.json', {})['scope'], (full / 'summary.txt').read_text()):
        assert scope.count(m.SCOPE) == 1
        assert 'Aphasia: core coverage INCOMPLETE, 3 of 6 core databases searched.' in scope and 'Embase (draft translation, not validated or saved)' in scope
        assert 'Practice: core coverage INCOMPLETE, 5 of 6' in scope and 'PubMed (last run failed: q2)' in scope
        assert 'All chapters are searched' not in scope and 'Dysphagia: core coverage' not in scope
    # A later alert-only run has no PubMed rows of its own: PubMed is judged on the published history, not assumed.
    alerts = tmp_path / 'alerts'; stage_alerts(alerts, [alert_row('Dysphagia synthetic alert record with a long title', chapter='dysphagia')])
    later = m.deliver(alerts, '501', tmp_path, Bucket, kind='alerts')
    assert 'PubMed (last run failed: q2)' in later['scope'] and 'no completed run recorded' not in later['scope']
    # With no PubMed run on record at all, every chapter is incomplete rather than presumed covered.
    (tmp_path / 'explorer/monthly-search.json').unlink()
    first = m.deliver(alerts, '502', tmp_path, Bucket, kind='alerts')
    assert all('PubMed (no completed run recorded)' in line for line in first['scope'].split('. Not searched: ')[1:])
    assert first['scope'].count('core coverage INCOMPLETE') == 3

def test_coverage_page_states_core_coverage_and_never_assumes_it():
    import subprocess
    script = '''
      const {coreCoverage, monthlyCoverage} = await import(process.argv[1]);
      const cell = (state, extra = {}) => ({strategy: 'q1', state, ...extra});
      const base = ['pubmed', 'scopus', 'psycinfo', 'embase', 'cinahl', 'web_of_science'];
      const part = (states) => ({databases: base.map((database, i) => ({database, searches: [].concat(states[i] ?? cell('active'))}))});
      const coverage = {chapters: {
        full: part([cell('connected')]),
        waiting: part([cell('connected'), cell('active', {received: false}), cell('active', {received: true})]),
        drafts: part([cell('connected'), cell('active'), cell('active'), cell('draft'), cell('draft'), cell('draft')]),
        mixed: part([cell('failed'), [cell('active'), cell('not_set_up')], cell('active', {expires: '2027-12-10'})]),
        empty: {databases: [{database: 'pubmed', searches: []}]},
      }};
      const run = {run_id: '1', month: '2027-01', date: '2027-01-02T00:00:00Z', scope: 's', chapters: {drafts: {added: 0, total_added: 0, searches: []}}};
      console.log(JSON.stringify({
        full: coreCoverage(coverage, 'full', '2027-01-01'), waiting: coreCoverage(coverage, 'waiting', '2027-01-01'),
        drafts: coreCoverage(coverage, 'drafts', '2027-01-01'), mixed: coreCoverage(coverage, 'mixed', '2027-01-01'),
        expired: coreCoverage(coverage, 'mixed', '2027-12-11'), empty: coreCoverage(coverage, 'empty', '2027-01-01'),
        absent: [coreCoverage(undefined, 'full'), coreCoverage({chapters: {}}, 'full'), monthlyCoverage({runs: [run]}, 'drafts').core],
        page: monthlyCoverage({runs: [run], coverage}, 'drafts').core,
      }));'''
    seen = json.loads(subprocess.check_output(['node', '--input-type=module', '-e', script, (m.ROOT / 'explorer/monthly-search.js').as_uri()], text=True))
    assert seen['full'] == 'Core databases: all 6 are searched for this chapter (PubMed, Scopus, APA PsycINFO, Embase, CINAHL, Web of Science).'
    assert seen['waiting'].endswith('1 saved alerts have not delivered yet, so their set-up is unconfirmed.') and seen['waiting'].startswith('Core databases: all 6')
    assert seen['drafts'] == seen['page'] == ('Core databases: INCOMPLETE. 3 of 6 are searched for this chapter. Not searched: Embase (draft translation, not validated or saved), '
                                              'CINAHL (draft translation, not validated or saved), Web of Science (draft translation, not validated or saved).')
    assert seen['mixed'] == 'Core databases: INCOMPLETE. 4 of 6 are searched for this chapter. Not searched: PubMed (last run failed), Scopus (no saved alert).'
    assert 'APA PsycINFO (saved alert expired)' in seen['expired'] and '3 of 6' in seen['expired']       # expiry is judged on the day the page is read
    assert 'INCOMPLETE' in seen['empty'] and 'PubMed (no search defined)' in seen['empty']
    assert all(text.startswith('Core database coverage has not been audited in this report. Do not assume') for text in seen['absent'])

def test_uncommitted_aphasia_id_is_renumbered_when_the_register_took_it(tmp_path, buckets):
    (tmp_path / 'screening').mkdir()
    S.save_candidates([dict(id='C0001', title='First register paper with a sufficiently long title', sources=[], screening=[])], tmp_path)
    out = tmp_path / 'out'; stage_alerts(out, [alert_row(LONG, chapter='aphasia')])
    m.deliver(out, '500', tmp_path, Bucket, kind='alerts')
    assert buckets[m.PRIVATE_BUCKET]['monthly/records.json'][0]['id'] == 'C0002'
    # The push failed and main meanwhile gave C0002 to another paper: checkout is reset, bucket is not.
    (tmp_path / 'screening/monthly-candidates.json').unlink()
    S.save_candidates(S.load_candidates(tmp_path) + [dict(id='C0002', title='A different paper that arrived concurrently on main', sources=[], screening=[])], tmp_path)
    summary = m.deliver(out, '500', tmp_path, Bucket, kind='alerts')
    monthly = buckets[m.PRIVATE_BUCKET]['monthly/records.json']
    assert [(r['id'], r['renumbered_from']) for r in monthly] == [('C0003', 'C0002')] and summary['chapters']['aphasia']['added'] == 1
    assert [r['id'] for r in S.load_candidates(tmp_path)] == ['C0001', 'C0002', 'C0003']
    # Once committed, the same collision is a real conflict and stops delivery.
    S.save_candidates([dict(id='C0003', title='Yet another paper claiming a committed monthly id', sources=[], screening=[])], tmp_path)
    with pytest.raises(RuntimeError):
        m.deliver(out, '501', tmp_path, Bucket, kind='alerts')

def test_wos_alert_round_trip_through_portal_import_and_redelivery(tmp_path, buckets, monkeypatch):
    import portal_import as PI
    import test_monthly_alerts as T
    (tmp_path / 'screening').mkdir()
    S.save_candidates([dict(id='C0001', title='An unrelated paper already in the register', first_author='Smith', authors='Smith J', year=2020, pmid='1',
                            sources=[{'search': 'S001'}], screening=[])], tmp_path)
    S.save_searches([dict(id='S001', database='pubmed', date='2026-10-27', hits=1, retrieved=1)], tmp_path)
    (tmp_path / 'screening/strategies.yaml').write_text((m.ROOT / 'screening/strategies.yaml').read_text())   # read-only copy of the protocol
    # The Git-backed Aphasia register is where title-only records are hardest, so this
    # synthetic fixture files the Practice-shaped alert under Aphasia.
    registry = [dict(a, chapter='aphasia', strategy='all_questions') if a['id'] == 'practice-web-of-science-q1' else a for a in T.REGISTRY]
    inbox, out = T.Store(), tmp_path / 'out'
    inbox_id = inbox.deliver(T.wos_email())
    offline = lambda url: (_ for _ in ()).throw(OSError('offline'))
    A.collect(out, inbox, registry, get=offline, environ={}, pause=0)
    first = m.deliver(out, '600', tmp_path, Bucket, kind='alerts')
    assert first['chapters']['aphasia']['added'] == 3 and first['alerts'] == {'processed': 1, 'records': 3, 'quarantined': 0, 'failed': 0, 'truncated': []}
    A.archive(out, inbox, run_id='600')
    public = m.read(tmp_path / 'screening/monthly-candidates.json', [])
    assert [r['id'] for r in public] == ['C0002', 'C0003', 'C0004'] and [r['title'] for r in public] == T.WOS_TITLES
    assert all('authors' not in r and 'year' not in r and 'abstract' not in r for r in public)        # title-only records
    assert public[0]['sources'][0]['search'] == f'monthly-alert-web_of_science-all_questions-{inbox_id[:12]}'
    recorded = m.read(tmp_path / 'screening/monthly-searches.json', [])[0]
    assert recorded['id'] == public[0]['sources'][0]['search'] and recorded['database'] == 'web_of_science' and recorded['retrieved'] == 3
    assert recorded['for'] == S.strategy(S.load_strategies(m.ROOT), 'all_questions')['for'] and recorded['for']
    # The portal's importer applies a reviewer decision: the record moves into candidates.yaml.
    state = {'candidates': S.load_candidates(tmp_path)}
    message = PI.apply_screen({'id': 'C0003', 'stage': 'title_abstract', 'decision': 'exclude', 'reason': 'not_stroke', 'submitted': '2026-12-11T01:00:00Z', '_record': 'r1.json'}, 'michele', True, state)
    assert 'exclude' in str(message)
    S.save_candidates(state['candidates'], tmp_path)
    data = S.collect(tmp_path)
    by_id = {r['id']: r for r in data['candidates']}
    assert by_id['C0003']['stage'] == 'excluded_ta' and by_id['C0002']['stage'] == 'awaiting_ta' and by_id['C0002']['arm'] == 'databases'
    assert data['prisma']['identification']['databases']['byDatabase']['web_of_science'] == 3
    # The same alert arrives again by another route (new Message-ID) together with one new paper.
    extra = 'A fourth synthetic title that the first alert did not contain'
    resent = T.WOS_TEXT.replace('has 3 new records', 'has 4 new records').replace('Showing 3 of the 3', 'Showing 4 of the 4') \
        .replace('View all new records', extra + '\nBRAIN\nSnippet ...\n\nView all new records')
    inbox.deliver(T.make_email('Web of Science Alerts <noreply@clarivate.com>', 'Web of Science Alert - Stroke KB Practice q1', resent, message_id='<wos-2@clarivate.test>'))
    A.collect(out, inbox, registry, get=offline, environ={}, pause=0)
    second = m.deliver(out, '601', tmp_path, Bucket, kind='alerts')       # must not stop on the by-id guard
    assert second['chapters']['aphasia'] == dict(second['chapters']['aphasia'], added=1, already_present=3, total_added=4)
    monthly = buckets[m.PRIVATE_BUCKET]['monthly/records.json']
    assert [r['id'] for r in monthly] == ['C0002', 'C0003', 'C0004', 'C0005'] and monthly[3]['title'] == extra
    assert [len(r['sources']) for r in monthly] == [2, 2, 2, 1] and all('screening' not in r for r in monthly)
    final = {r['id']: r for r in S.load_candidates(tmp_path)}
    assert final['C0003']['screening'][0]['decision'] == 'exclude' and len(final) == 5
    assert len({s['id'] for s in S.load_searches(tmp_path)}) == 3                                 # S001 and one record per alert message
    assert m.deliver(out, '601', tmp_path, Bucket, kind='alerts')['added'] == 1                    # retry of the same run is stable

def test_portal_abstracts_match_by_id_then_pmid_then_doi_and_never_by_missing_identifier(monkeypatch, tmp_path):
    import publish_portal as P
    import screen as SC
    rows = [dict(id='C1', stage='awaiting_ta', discovered_at='2027-01-01', title='By id'),
            dict(id='C2', stage='awaiting_ta', discovered_at='2027-01-01', pmid='22'),
            dict(id='C3', stage='awaiting_ta', discovered_at='2027-01-01', doi='10.1/Three'),
            dict(id='C4', stage='awaiting_ta', discovered_at='2027-01-01', title='No identifiers at all'),
            dict(id='C5', stage='awaiting_ta', discovered_at='2027-01-01', pmid='55'),
            dict(id='C6', stage='awaiting_ta', pmid='22')]
    monkeypatch.setattr(SC, 'load_abstracts', lambda: {'C5': 'Cached abstract'})
    monkeypatch.setattr(P.S, 'collect', lambda root: dict(candidates=rows, searches=[], reasons={}, stageLabels={}))
    monkeypatch.setattr(P.S, 'load_candidates', lambda root: rows)
    monkeypatch.setattr(P.S, 'load_strategies', lambda: {})
    m.write(tmp_path / 'screening/monthly-private.json', [
        {'id': 'C1', 'abstract': 'Abstract one'}, {'id': 'PLE-x', 'pmid': '22', 'abstract': 'Abstract two'},
        {'id': 'PLE-y', 'doi': 'https://doi.org/10.1/three', 'abstract': 'Abstract three'},
        {'id': 'PLE-z', 'pmid': None, 'doi': None, 'abstract': 'Title-only abstract'}, {'id': 'C5', 'pmid': '55', 'abstract': ''}])
    bundle = P.screening_bundle(tmp_path, ta_limit=10)
    abstracts = {r['id']: r['abstract'] for r in bundle['candidates']}
    assert abstracts == {'C1': 'Abstract one', 'C2': 'Abstract two', 'C3': 'Abstract three', 'C4': '', 'C5': 'Cached abstract', 'C6': ''}


# ---------------------------------------------------------------- cross-review regressions

def test_title_only_row_that_fits_several_papers_is_kept_apart_not_merged_into_the_first():
    y2019 = dict(id='PLE-2019', title=LONG, year=2019, authors=['Smith J'], screening=[{'decision': 'exclude'}])
    y2021 = dict(id='PLE-2021', title=LONG, year=2021, authors=['Smith J'])
    undated = alert_row(LONG)                                                        # no year, no author, no identifier
    result, added = m.merge([y2019, y2021], [copy.deepcopy(undated)], 'practice', '20', DATE)
    assert len(added) == 1 and added[0]['ambiguous_match'] is True and added[0]['id'] not in ('PLE-2019', 'PLE-2021')
    assert y2019 == dict(id='PLE-2019', title=LONG, year=2019, authors=['Smith J'], screening=[{'decision': 'exclude'}]) and 'sources' not in y2021
    # The same alert again (a retry, then another message): it joins the record kept apart; no third copy.
    for batch in ('b' * 32, 'c' * 32):
        again, more = m.merge(result, [alert_row(LONG, batch=batch)], 'practice', '21', DATE)
        assert more == [] and len(again) == 3
    assert len(added[0]['sources']) == 2
    # A dated row has one compatible paper and joins it; a row with the paper's DOI is not ambiguous either.
    assert m.merge(result, [alert_row(LONG, year=2021)], 'practice', '22', DATE)[1] == []
    held = dict(id='PLE-doi', title=LONG, year=2020, doi='10.1/z', discovery_run='1', sources=[])
    _, more = m.merge([y2019, y2021, held], [alert_row(LONG, doi='10.1/Z')], 'practice', '23', DATE)
    assert more == [] and len(held['sources']) == 1
    # Two register copies of one paper are one match, not an ambiguity.
    twin = dict(id='PLE-twin', title=LONG, year=2019, first_author='Smith')
    assert m.merge([y2019, twin], [alert_row(LONG)], 'practice', '24', DATE)[1] == []
    # Within one batch: an undated row between two dated papers of the same title stays separate.
    rows = m.collapse([m.prepare(r) for r in (alert_row(LONG, year=2019, batch='1' * 32), alert_row(LONG, year=2021, batch='2' * 32), alert_row(LONG, batch='3' * 32))])
    assert [(r['year'], r.get('ambiguous_match')) for r in rows] == [(2019, None), (2021, None), (None, True)]
    assert m.candidate_row(dict(added[0], discovered_at=DATE), 'practice')['ambiguous_match'] is True

def test_database_accessions_match_within_one_database_and_authors_by_family_name():
    eid = dict(title='A', accession='2-s2.0-85000000001', accession_database='scopus')
    assert m.match_kind(eid, dict(title='B', accessions=['scopus:2-s2.0-85000000001'])) == 'id'
    assert not m.matches(dict(eid, title=LONG), dict(title=LONG, accession='2-s2.0-85000000002', accession_database='scopus'))     # two Scopus records
    assert m.matches(dict(eid, title=LONG), dict(title=LONG, accession='WOS:000000000000001', accession_database='web_of_science'))  # other database: the title decides
    assert not m.matches(dict(title='A', accession='180000001', accession_database='cinahl'), dict(title='B', accession='180000001', accession_database='medline'))
    assert not m.matches(dict(eid, doi='10.1/x'), dict(eid, doi='10.1/y'))                                                        # a DOI conflict still decides
    # One paper found through Scopus twice and Embase once keeps every accession.
    rows = [alert_row(LONG, accession='2-s2.0-1', accession_database='scopus', accessions=['scopus:2-s2.0-1']),
            alert_row('Another wording of the same Scopus record', accession='2-s2.0-1', accession_database='scopus', batch='c' * 32),
            alert_row(LONG, database='embase', batch='e' * 32, accession='L77', accession_database='embase')]
    _, added = m.merge([], rows, 'practice', '30', DATE)
    assert len(added) == 1 and added[0]['accessions'] == ['embase:l77', 'scopus:2-s2.0-1'] and len(added[0]['sources']) == 3
    # Two different family names never match because the given name is shared.
    smith, palazzo = dict(title=LONG, year=2026, authors=['John Smith']), dict(title=LONG, year=2026, authors=['John Palazzo'])
    assert not m.matches(smith, palazzo) and not m.matches(dict(smith, authors=['Smith, John']), dict(palazzo, authors=['Palazzo, John']))
    assert m.matches(smith, dict(title=LONG, year=2026, authors=['Smith JA'])) and not m.matches(smith, dict(title=LONG, year=2026, first_author='John'))

@pytest.mark.parametrize('title', ['Aphasia', 'Афазия после инсульта', '失語症のリハビリテーション', 'Aphasia after stroke'])
def test_short_non_latin_and_title_only_aphasia_records_survive_later_deliveries(tmp_path, buckets, title):
    (tmp_path / 'screening').mkdir()
    S.save_candidates([dict(id='C0001', title='An unrelated paper already in the register', sources=[], screening=[])], tmp_path)
    out = tmp_path / 'out'; stage_alerts(out, [alert_row(title, chapter='aphasia')])
    assert not m.matches(dict(title=title), dict(title=title))                       # too little to match two papers on...
    assert m.deliver(out, '700', tmp_path, Bucket, kind='alerts')['added'] == 1
    for run in ('701', '702'):                                                       # ...but the assigned record is itself on every later run
        later = m.deliver(out, run, tmp_path, Bucket, kind='alerts')
        assert later['added'] == 0 and later['chapters']['aphasia']['total_added'] == 1
    assert [r['id'] for r in buckets[m.PRIVATE_BUCKET]['monthly/records.json']] == ['C0002']
    # A reviewer's decision moved it into candidates.yaml, where it lost its sources: the id and title still tie it.
    S.save_candidates(S.load_candidates(tmp_path)[:1] + [dict(id='C0002', title=title.upper() + ' ', sources=[], screening=[{'decision': 'exclude'}])], tmp_path)
    (tmp_path / 'screening/monthly-candidates.json').write_text(json.dumps([dict(id='C0002', title=title)]))
    assert m.deliver(out, '703', tmp_path, Bucket, kind='alerts')['added'] == 0
    assert m.same_assigned(dict(id='C9', title=title, sources=[{'search': 's', 'record': '1'}]), dict(id='C9', title='Corrected title', sources=[{'search': 's', 'record': '1'}]))
    assert not m.same_assigned(dict(id='C9', title=title, doi='10.1/a'), dict(id='C9', title=title, doi='10.1/b'))
    # A different paper under the committed id is still a collision.
    S.save_candidates(S.load_candidates(tmp_path)[:1] + [dict(id='C0002', title='A different paper that took the same id', sources=[], screening=[])], tmp_path)
    with pytest.raises(RuntimeError):
        m.deliver(out, '704', tmp_path, Bucket, kind='alerts')

def test_records_stored_before_a_failed_push_are_delivered_by_the_next_run(tmp_path, buckets):
    (tmp_path / 'screening').mkdir(); S.save_candidates([], tmp_path)
    out = tmp_path / 'out'
    stage_alerts(out, [alert_row(LONG, chapter='aphasia', abstract='Licensed abstract.', abstract_source='alert:scopus'),
                       alert_row('A practice record that the failed run also stored privately', doi='10.1/p')])
    assert m.deliver(out, '800', tmp_path, Bucket, kind='alerts')['added'] == 2
    # Every push of run 800 failed: main (this checkout) never saw it. The buckets keep the records.
    for path in ('explorer/monthly-search.json', 'screening/monthly-candidates.json', 'screening/monthly-searches.json'):
        (tmp_path / path).unlink()
    (out / 'screening-candidates.json').unlink()
    assert [r['discovery_run'] for r in buckets[m.PRIVATE_BUCKET]['monthly/records.json']] == ['800']
    # Next run, new run id: the inbox was not filed, so the same alerts are staged again, plus one new record.
    stage_alerts(out, [alert_row(LONG, chapter='aphasia', abstract='Licensed abstract.', abstract_source='alert:scopus'),
                       alert_row('A practice record that the failed run also stored privately', doi='10.1/p'),
                       alert_row('A practice record that is new in the second run', doi='10.1/q', batch='c' * 32)])
    second = m.deliver(out, '801', tmp_path, Bucket, kind='alerts')
    shared = m.read(out / 'screening-candidates.json', [])
    assert sorted((r['chapter'], r['doi'], r['discovery_run'], r.get('recovered_from_run')) for r in shared) == \
        [('aphasia', '', '801', '800'), ('practice', '10.1/p', '801', '800'), ('practice', '10.1/q', '801', None)]
    assert len({r['id'] for r in shared}) == 3 and shared[0]['abstract'] == 'Licensed abstract.'
    assert (second['added'], second['chapters']['aphasia']['added'], second['chapters']['practice']['added']) == (3, 1, 2)
    assert buckets[m.PRIVATE_BUCKET]['monthly/runs/801/screening-candidates.json'] == shared
    assert [r['id'] for r in m.read(tmp_path / 'screening/monthly-candidates.json', [])] == ['C0001']
    assert [r['run_id'] for r in m.read(tmp_path / 'explorer/monthly-search.json', {})['runs']] == ['801']
    # Run 801 reached main. A later run delivers only what is new; a repeat of 801 itself is stable.
    assert m.deliver(out, '801', tmp_path, Bucket, kind='alerts')['added'] == 3
    third = m.deliver(out, '802', tmp_path, Bucket, kind='alerts')
    assert third['added'] == 0 and m.read(out / 'screening-candidates.json', None) == []
    # A failed run followed by a day with nothing pending: the stored records are still delivered.
    assert m.unpublished(tmp_path, Bucket) == 0
    stage_alerts(out, [alert_row('A record stored by a run whose push failed, with no alert pending afterwards', chapter='dysphagia', batch='d' * 32)])
    m.deliver(out, '803', tmp_path, Bucket, kind='alerts')
    history = m.read(tmp_path / 'explorer/monthly-search.json', {})
    history['runs'] = [r for r in history['runs'] if r['run_id'] != '803']; m.write(tmp_path / 'explorer/monthly-search.json', history)
    assert m.unpublished(tmp_path, Bucket) == 1
    quiet = tmp_path / 'quiet'; stage_alerts(quiet, [], pending=0)
    recovered = m.deliver(quiet, '804', tmp_path, Bucket, kind='alerts')
    assert recovered['chapters']['dysphagia']['added'] == 1 and [r['recovered_from_run'] for r in m.read(quiet / 'screening-candidates.json', [])] == ['803']
    assert m.unpublished(tmp_path, Bucket) == 0 and m.deliver(quiet, '805', tmp_path, Bucket, kind='alerts') is None
    assert all(r['discovery_run'] == '801' for b in ('stroke-aphasia-kb-pdfs', 'stroke-kb-practice-private') for r in buckets[b]['monthly/records.json'])

SECRET_FEED = 'https://search.ebscohost.com/alerts/get.aspx?sid=0123456789abcdef&token=ZXhhbXBsZS1zZWNyZXQtdG9rZW4'   # no /rss/ in it
SNIPPET = 'This synthetic snippet examines what a licensed abstract would say before it is cut off in the middle of a wor...'

def test_git_overlay_and_artifact_share_one_public_projection(tmp_path, buckets):
    (tmp_path / 'screening').mkdir(); S.save_candidates([], tmp_path)
    buckets[m.PRIVATE_BUCKET]['monthly-alerts/feeds.json'] = {'practice-medline-q1': SECRET_FEED}
    # What an earlier parser could have stored: a snippet as the journal, the feed address as a link and inside a title.
    leaky = alert_row('Synthetic record whose title quotes ' + SECRET_FEED, chapter='aphasia', journal=SNIPPET, abstract='Licensed abstract.', abstract_source='alert:web_of_science',
                      authors=['Smith, John'], first_author='Smith')
    leaky['sources'][0].update(source_url=SECRET_FEED, alert_name='Alert read from ' + SECRET_FEED)
    open_row = dict(row('9'), chapter='aphasia', title='A PubMed record delivered in the same run', abstract='PubMed abstract.', journal='Aphasiology')
    out = tmp_path / 'out'; stage_alerts(out, [leaky]); m.write(out / 'candidates.json', [open_row])
    m.write(out / 'report.json', [{'chapter': 'aphasia', 'database': 'pubmed', 'strategy': 'q1', 'new_unique': 1, 'date': DATE, 'status': 'complete'}])
    m.deliver(out, '900', tmp_path, Bucket, kind='full')
    private = buckets[m.PRIVATE_BUCKET]['monthly/records.json']
    assert private[1]['journal'] == SNIPPET and private[1]['abstract'] == 'Licensed abstract.'       # the private copy is complete
    # Git: nothing licensed, no snippet, no feed address in any committed file.
    committed = ''.join((tmp_path / p).read_text() for p in ('screening/monthly-candidates.json', 'screening/monthly-searches.json', 'explorer/monthly-search.json'))
    for secret in (SECRET_FEED, 'ZXhhbXBsZS1zZWNyZXQtdG9rZW4', '0123456789abcdef', SNIPPET, 'cut off in the middle', 'Licensed abstract', 'PubMed abstract'):
        assert secret not in committed
    public = m.read(tmp_path / 'screening/monthly-candidates.json', [])
    assert [set(r) & {'abstract', 'abstract_withheld', 'abstract_truncated', 'chapter'} for r in public] == [set(), set()]
    assert public[0]['journal'] == 'Aphasiology' and 'journal' not in public[1] and 'source_url' not in public[1]['sources'][0]
    assert public[1]['title'] == 'Synthetic record whose title quotes ' + A.WITHHELD and public[1]['authors'] == 'Smith, John'
    # Artifact: the same projection, keeping only what PubMed supplied.
    (out / 'alerts-summary.txt').write_text('read ' + SECRET_FEED + '\n')
    m.write(out / 'leftover.json', {'rows': [dict(private[1])], 'note': SECRET_FEED})
    assert m.sanitize(out, [SECRET_FEED]) >= 3
    uploaded = ''.join(p.read_text() for p in out.iterdir())
    for secret in (SECRET_FEED, 'ZXhhbXBsZS1zZWNyZXQtdG9rZW4', '0123456789abcdef', SNIPPET, 'cut off in the middle', 'Licensed abstract'):
        assert secret not in uploaded
    shared = {r['title'][:9]: r for r in m.read(out / 'screening-candidates.json', [])}
    assert shared['A PubMed ']['abstract'] == 'PubMed abstract.' and (shared['Synthetic']['abstract'], shared['Synthetic']['abstract_withheld'], shared['Synthetic']['journal']) == ('', True, '')
    assert m.sanitize(out, [SECRET_FEED]) == 0
    # Both outputs are the one helper: the Git row is the artifact row minus the fields Git never holds.
    clean = A.redactor([SECRET_FEED])
    safe = m.public_safe(private[1], clean)
    assert m.public_row(private[1], clean) == {k: v for k, v in dict(safe, authors='Smith, John').items() if k not in m.PRIVATE_FIELDS and v not in (None, '', [])}
    # Addresses come from the Actions secret and, when this process can reach it, the private bucket.
    assert m.configured_feeds(Bucket, {'ALERT_RSS_FEEDS': json.dumps({'a': 'https://x.test/1'})}) == ['https://x.test/1']
    assert sorted(m.configured_feeds(Bucket, {'CLOUDFLARE_ACCOUNT_ID': 'x', 'CLOUDFLARE_API_TOKEN': 'y', 'ALERT_RSS_FEEDS': json.dumps({'a': 'https://x.test/1'})})) == sorted(['https://x.test/1', SECRET_FEED])
    class Down:
        def __init__(self, name): pass
        def get(self, key, default=None): raise RuntimeError('R2 GET failed')
    with pytest.raises(RuntimeError):                                                # unreadable bucket: no upload
        m.configured_feeds(Down, {'CLOUDFLARE_ACCOUNT_ID': 'x', 'CLOUDFLARE_API_TOKEN': 'y'})

def test_coverage_reads_the_newest_result_by_date_and_keeps_partial_until_a_complete_export():
    import subprocess
    script = '''
      const {monthlyCoverage} = await import(process.argv[1]);
      const alerts = [{id: 'practice-scopus-q1', chapter: 'practice', database: 'scopus', strategy: 'q1', status: 'active'}];
      const run = (id, date, rows) => ({run_id: id, month: '2027-01', date, scope: 's', chapters: {practice: {added: 0, total_added: 0, searches: rows}}});
      const row = (date, extra) => ({alert_id: 'practice-scopus-q1', database: 'scopus', strategy: 'q1', date, retrieved: 1, hits: 1, truncated: false, via: 'email', ...extra});
      const pubmed = (date, hits) => ({database: 'pubmed', strategy: 'q1', status: 'complete', hits, date});
      const runs = [
        run('3', '2027-01-09T00:00:00Z', [row('2027-01-03T00:00:00Z', {retrieved: 5}), pubmed('2026-12-01T00:00:00Z', 7)]),   // an older alert, filed late
        run('2', '2027-01-08T00:00:00Z', [row('2027-01-07T00:00:00Z', {retrieved: 9}), pubmed('2027-01-01T00:00:00Z', 8)]),
        run('1', '2027-01-02T00:00:00Z', [row('2027-01-01T00:00:00Z', {truncated: true, retrieved: 25, hits: 40})]),
      ];
      const rows = (extra = []) => monthlyCoverage({alerts, runs: [...extra, ...runs]}, 'practice').rows;
      console.log(JSON.stringify({
        late: rows(),
        email: rows([run('4', '2027-01-10T00:00:00Z', [row('2027-01-10T00:00:00Z', {retrieved: 2})])]),
        partialExport: rows([run('4', '2027-01-10T00:00:00Z', [row('2027-01-10T00:00:00Z', {via: 'export', truncated: true, retrieved: 30, hits: 40})])]),
        oldExport: rows([run('4', '2027-01-10T00:00:00Z', [row('2026-12-20T00:00:00Z', {via: 'export', retrieved: 3})])]),
        complete: rows([run('4', '2027-01-10T00:00:00Z', [row('2027-01-10T00:00:00Z', {via: 'export', retrieved: 40, hits: 40})])]),
      }));'''
    seen = json.loads(subprocess.check_output(['node', '--input-type=module', '-e', script, (m.ROOT / 'explorer/monthly-search.js').as_uri()], text=True))
    assert seen['late'] == ['PubMed / q1: complete · 8 matching references · 2027-01-01',
                            'Scopus / q1: partial — full export needed · 9 records received 2027-01-07 · partial alert of 2027-01-01 still needs its full export']
    assert seen['email'][1].startswith('Scopus / q1: partial — full export needed · 2 records received 2027-01-10')   # a later complete email does not clear it
    assert seen['partialExport'][1] == 'Scopus / q1: partial — full export needed · 30 records of 40 received 2027-01-10'
    assert seen['oldExport'][1].startswith('Scopus / q1: partial — full export needed · 9 records')                  # an export from before the partial alert
    assert seen['complete'][1] == 'Scopus / q1: connected · 40 records received 2027-01-10'

def test_baseline_reconciliation_delivers_only_missing_records_with_provenance(tmp_path):
    (tmp_path/'screening').mkdir()
    existing=dict(row('1'),id='C0001',screening=[{'decision':'exclude'}])
    S.save_candidates([existing],tmp_path)
    out=tmp_path/'out';out.mkdir()
    m.write(out/'candidates.json',[dict(row(p),chapter='aphasia') for p in ('1','2')])
    m.write(out/'report.json',[dict(chapter='aphasia',database='pubmed',strategy='q1',status='baseline',
        reconciliation=True,staged_unique=2,reconciliation_unique=2,new_unique=None,hits=2,
        date='2026-12-11T04:00:00+00:00')])
    stores={b:{'screening/records.json':{'chunks':['records-000.json']},'screening/records-000.json':[]} for b in m.BUCKETS.values()}
    class Store:
        def __init__(self,b): self.data=stores[b]
        def get(self,k,default=None): return self.data.get(k,default)
        def put(self,k,v): self.data[k]=v
    first=m.deliver(out,'reconcile',tmp_path,Store)
    assert first['added']==1
    assert first['chapters']['aphasia']['already_present']==1
    assert first['chapters']['aphasia']['searches'][0]['reconciled_added']==1
    searches=m.read(tmp_path/'screening/monthly-searches.json',[])
    assert len(searches)==1 and searches[0]['retrieved']==1 and searches[0]['hits']==2
    assert 'not necessarily newly published' in first['scope']
    assert m.deliver(out,'reconcile',tmp_path,Store)==first
    assert S.load_candidates(tmp_path)[0]['screening']==[{'decision':'exclude'}]
    assert [r['pmid'] for r in m.read(out/'screening-candidates.json',[])]==['2']

@pytest.mark.parametrize('recover_kind', ['alerts', 'full'])
def test_reconciliation_recovery_preserves_search_counts_after_failed_publication(tmp_path, buckets, recover_kind):
    (tmp_path/'screening').mkdir()
    S.save_candidates([dict(row('1'),id='C0001',screening=[{'decision':'exclude'}])],tmp_path)
    out=tmp_path/'out';out.mkdir()
    m.write(out/'candidates.json',[dict(row(p),chapter='aphasia') for p in ('1','2')])
    m.write(out/'report.json',[dict(chapter='aphasia',database='pubmed',strategy='q1',status='baseline',
        reconciliation=True,staged_unique=2,reconciliation_unique=2,new_unique=None,hits=2,
        query='original PubMed query',date='2026-12-11T04:00:00+00:00')])
    assert m.deliver(out,'initial',tmp_path,Bucket)['added']==1
    assert buckets[m.PRIVATE_BUCKET]['monthly/runs/initial/searches.json'][0]['id']=='monthly-initial-q1'
    def failed_publication():
        for path in ('explorer/monthly-search.json','screening/monthly-candidates.json','screening/monthly-searches.json'):
            (tmp_path/path).unlink()
    failed_publication()
    quiet=tmp_path/'quiet';quiet.mkdir()
    recover=quiet if recover_kind=='alerts' else out
    # Recovery has a new run ID; the daily route has no PubMed retrieval/report at all.
    second=m.deliver(recover,'recovery',tmp_path,Bucket,kind=recover_kind)
    assert second['added']==1
    searches=m.read(tmp_path/'screening/monthly-searches.json',[])
    original=next(s for s in searches if s['id']=='monthly-initial-q1')
    assert original['retrieved']==1 and original['query']=='original PubMed query'
    assert sum(s['retrieved'] for s in searches)==1
    assert buckets[m.PRIVATE_BUCKET]['monthly/progress.json']=={'records':1,'added':1}
    repeated=m.deliver(recover,'recovery',tmp_path,Bucket,kind=recover_kind)
    assert repeated is None if recover_kind=='alerts' else repeated==second
    # Even a second lost publication retains the original stable ID and its count.
    failed_publication()
    third=m.deliver(quiet,'daily-retry',tmp_path,Bucket,kind='alerts')
    assert third['added']==1
    assert buckets[m.PRIVATE_BUCKET]['monthly/progress.json']=={'records':1,'added':1}
    recovered_searches=m.read(tmp_path/'screening/monthly-searches.json',[])
    assert next(s['retrieved'] for s in recovered_searches if s['id']=='monthly-initial-q1')==1
    assert sum(s['retrieved'] for s in recovered_searches)==1
    # A later full reconciliation sees the committed record; it must not count it again.
    final=m.deliver(out,'full-retry',tmp_path,Bucket)
    assert final['added']==0 and final['chapters']['aphasia']['searches'][0]['reconciled_added']==0
    assert buckets[m.PRIVATE_BUCKET]['monthly/progress.json']=={'records':1,'added':1}
    assert S.load_candidates(tmp_path)[0]['screening']==[{'decision':'exclude'}]
