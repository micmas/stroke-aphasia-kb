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
    # Web of Science is a saved alert for Practice; Aphasia's is still a draft. The Git-backed
    # Aphasia register is where title-only records are hardest, so the test files the same
    # alert under Aphasia.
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
