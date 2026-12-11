#!/usr/bin/env python3
"""Deliver monthly references to screening; private abstracts stay in R2 and decisions are unchanged.

    monthly_delivery.py --output monthly-results --run-id ID [--kind full|alerts]
    monthly_delivery.py --attach-pdf-summary monthly-results/pdf-summary.json --run-id ID
    monthly_delivery.py --sanitize-artifact monthly-results
    monthly_delivery.py --unpublished

`full` delivers the PubMed re-queries plus any staged saved-alert records; `alerts`
delivers staged alert records only and does nothing when none are pending and no earlier
run left records unpublished. `--unpublished` counts those records.
"""
import argparse
import datetime as dt
from zoneinfo import ZoneInfo
import hashlib
import json
import os
from pathlib import Path
import screening as S
from collect_open_access import R2
import monthly_alerts as A
ROOT = Path(__file__).resolve().parents[1]
BUCKETS = {'aphasia':'stroke-aphasia-kb-pdfs','dysphagia':'dysphagia-kb-private','practice':'stroke-kb-practice-private'}
PRIVATE_BUCKET = 'stroke-aphasia-kb-pdfs'
PREFIXES = {'dysphagia':'DYS-','practice':'PLE-'}
PRIVATE_FIELDS = ('abstract','abstract_truncated','abstract_withheld','stage','suggestion','chapter')   # never in the Git overlay
PRIVATE_KEYS = ('message_key','content_key','snippet')                                                # never in any public output
SCOPE = ('PubMed is re-queried monthly. Saved Scopus, Embase, Web of Science and EBSCOhost alerts are imported when their '
         'emails, feeds or exports arrive. Added means new screening candidates, not included studies or approved findings.')
PDF_COUNTS = ('attempted','available','not_found','retry','excluded')
def read(path, default):
    return json.loads(path.read_text()) if path.exists() else default
def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n')
def when(text):
    return dt.datetime.fromisoformat(str(text).replace('Z','+00:00'))

def _conflict(a,b):
    """Different DOIs or different PMIDs: two papers, whatever else they share."""
    ids=[(A.clean_doi(a.get('doi')),A.clean_doi(b.get('doi'))),(str(a.get('pmid') or '').strip(),str(b.get('pmid') or '').strip())]
    return any(x and y and x!=y for x,y in ids)

def _title(row):
    """A comparison key for a title of any length and script."""
    return A.title_key(row.get('title')) or ' '.join(str(row.get('title') or '').split()).casefold()

def same_item(a,b):
    """The same delivered item seen twice (a retry, a re-collected message): shared discovery
    provenance (search and record), the same title, no conflicting identifier. The title may be
    short, non-Latin or all there is."""
    return bool(A.source_keys(a)&A.source_keys(b)) and not _conflict(a,b) and _title(a)==_title(b)

def match_kind(a,b):
    """How two records are one paper, or None. 'id': a shared DOI, PMID or database accession
    (Scopus EID, Web of Science UT, Embase PUI, EBSCOhost AN; each in its own namespace).
    'title': the normalised title, with no conflicting identifier, year or first-author family
    name; a side that lacks year or author (a title-only alert record) still matches on a
    title of 25+ characters."""
    ids=[(A.clean_doi(a.get('doi')),A.clean_doi(b.get('doi'))),(str(a.get('pmid') or '').strip(),str(b.get('pmid') or '').strip())]
    if any(x and y and x!=y for x,y in ids): return None
    if any(x and x==y for x,y in ids): return 'id'
    ka,kb=A.accession_keys(a),A.accession_keys(b)
    if ka&kb: return 'id'
    if {k.split(':',1)[0] for k in ka}&{k.split(':',1)[0] for k in kb}: return None   # two different records of one database
    title=A.title_key(a.get('title'))
    if not title or title!=A.title_key(b.get('title')): return None
    years=A.clean_year(a.get('year')),A.clean_year(b.get('year'))
    if all(years) and years[0]!=years[1]: return None
    agree=A.surnames_agree(a,b)
    if agree is False: return None
    return 'title' if (all(years) and agree is True) or len(title)>=25 else None

def matches(a,b):
    """Same paper? See match_kind."""
    return match_kind(a,b) is not None

class Index:
    """Finds the register record an incoming row is, without comparing every pair."""
    def __init__(self,rows=()):
        self.tables={}
        for row in rows: self.add(row)
    @staticmethod
    def keys(row):
        named=(('doi',A.clean_doi(row.get('doi'))),('pmid',str(row.get('pmid') or '').strip()),('title',A.title_key(row.get('title'))))
        return [('source',k) for k in A.source_keys(row)]+[k for k in named if k[1]]+[('accession',k) for k in A.accession_keys(row)]
    def add(self,row):
        for key in self.keys(row):
            held=self.tables.setdefault(key,[])
            if not any(old is row for old in held): held.append(row)
    def find(self,row):
        """(record, ambiguous). The same delivered item (see same_item) or a shared identifier
        decides. A title match must be unique: a row that fits several records which
        are not one paper (the same title in different years) is given to none of them and
        comes back ambiguous, so it is kept apart for a person. Its later copies join it."""
        tiers={'source':[],'id':[],'title':[]}
        for key in self.keys(row):
            for old in self.tables.get(key,()):
                kind='source' if key[0]=='source' and same_item(row,old) else match_kind(row,old)
                if kind and not any(old is seen for seen in tiers[kind]): tiers[kind].append(old)
        for kind in ('source','id'):
            if tiers[kind]: return tiers[kind][0],False
        hits=tiers['title']
        if not hits: return None,False
        plain=[h for h in hits if not h.get('ambiguous_match')];held=[h for h in hits if h.get('ambiguous_match')]
        if plain and all(matches(x,y) for i,x in enumerate(plain) for y in plain[i+1:]): return plain[0],False
        if len(held)==1: return held[0],False
        return None,True

def prepare(row):
    """An incoming record in the delivery shape: clean identifiers, authors as a list."""
    authors=A.as_authors(row.get('authors'))
    out=dict(row,title=' '.join(str(row.get('title') or '').split()),doi=A.clean_doi(row.get('doi')),pmid=A.clean_pmid(row.get('pmid')),
             authors=authors,first_author=str(row.get('first_author') or (A.family_name(authors[0]) if authors else '')),
             year=A.clean_year(row.get('year')),journal=str(row.get('journal') or ''),abstract=str(row.get('abstract') or ''),
             sources=[dict(s) for s in row.get('sources') or []])
    if out['abstract'] and not out.get('abstract_source') and pubmed_abstract(out): out['abstract_source']='pubmed'
    return out

def _rank(row):
    text=row.get('abstract') or ''
    return (0 if not text else 3 if row.get('abstract_source')=='pubmed' else 1 if A.is_truncated(row) else 2,len(text))

def _unite(old,row):
    accessions=sorted(A.accession_keys(old)|A.accession_keys(row))
    if accessions and accessions!=old.get('accessions'): old['accessions']=accessions

def collapse(rows):
    """One row per paper within a batch: sources are united, gaps filled, the best abstract kept.
    A row that could be several of the batch's papers stays separate, flagged ambiguous_match."""
    out,index=[],Index()
    for row in rows:
        old,ambiguous=index.find(row)
        if old is None:
            if ambiguous: row['ambiguous_match']=True
            out.append(row);index.add(row);continue
        old['sources'].extend(s for s in row['sources'] if s not in old['sources'])
        if _rank(row)>_rank(old):
            old['abstract']=row['abstract']
            for key in ('abstract_source','abstract_truncated'):
                old.pop(key,None)
                if row.get(key): old[key]=row[key]
        for key in ('doi','pmid','journal','year','accession','accession_database','authors','first_author'):
            if not old.get(key) and row.get(key): old[key]=row[key]
        _unite(old,row);index.add(old)
    return out

def identity(row):
    """Deterministic identity of a new monthly record, whatever database reported it."""
    if row.get('pmid'): return 'monthly:pubmed:'+str(row['pmid'])
    if row.get('doi'): return 'monthly:doi:'+row['doi']
    if row.get('accession'): return f'monthly:{row.get("accession_database") or "alert"}:{row["accession"]}'
    return f'monthly:title:{A.title_key(row.get("title"))}|{row.get("year") or ""}|{A.first_author(row)}'

def new_id(chapter,row,taken):
    """(id, identity_conflict). Aphasia continues the C sequence; other chapters hash the identity,
    re-hashing with a salt when a different paper already holds that id."""
    if chapter=='aphasia': return S.next_id([{'id':i} for i in taken]),False
    key=identity(row);salt=0
    while True:
        rid=PREFIXES[chapter]+hashlib.sha256((key+(f'#{salt}' if salt else '')).encode()).hexdigest()[:16]
        if rid not in taken: return rid,bool(salt)
        salt+=1

def provenance(source,row,run_id,date):
    if source.get('search'): return dict(source)                     # saved alert: staged by monthly_alerts
    return dict(source,search=f'monthly-{run_id}-{source["strategy"]}',file=f'pubmed/monthly/{run_id}',record=row['pmid'],date=date)

def merge(existing,incoming,chapter,run_id,date):
    """Admit papers the register lacks. A paper already delivered by monitoring gains the new
    sources; its decisions, and every record of the ordinary register, are left untouched. A row
    whose title fits several different register papers is admitted separately, flagged
    ambiguous_match, instead of being merged into the first of them."""
    result=list(existing);added=[];index=Index(result);taken={r['id'] for r in result}
    for row in collapse([prepare(r) for r in incoming]):
        sources=[provenance(s,row,run_id,date) for s in row['sources']]
        old,ambiguous=index.find(dict(row,sources=sources))
        if old is not None:
            if old.get('discovery_run'):
                known={(s.get('search'),str(s.get('record'))) for s in old.get('sources') or []}
                old.setdefault('sources',[]).extend(s for s in sources if (s.get('search'),str(s.get('record'))) not in known)
                _unite(old,row);index.add(old)
            continue
        rid,conflict=new_id(chapter,row,taken)
        item=dict(row,id=rid,sources=sources,discovered_at=date,discovery_run=str(run_id))
        if conflict: item['identity_conflict']=True
        if ambiguous: item['ambiguous_match']=True
        item.pop('chapter',None);result.append(item);added.append(item);index.add(item);taken.add(rid)
    return result,added

def pubmed_abstract(row):
    if row.get('abstract_source'): return row['abstract_source']=='pubmed'
    sources=row.get('sources') or []
    return bool(sources) and all(isinstance(s,dict) and s.get('database')=='pubmed' for s in sources)

def public_safe(value,clean):
    """The one projection every public output passes through, whether it is committed to Git or
    uploaded as a workflow artifact. Licensed and alert-derived abstracts are withheld (only
    PubMed's stay); text that may be an abstract snippet is never left as a journal; private
    keys are dropped; feed addresses are removed from every string, and a link that was one is
    removed. `clean` is A.redactor(configured feed addresses)."""
    if isinstance(value,list): return [public_safe(v,clean) for v in value]
    if isinstance(value,dict):
        out={k:public_safe(v,clean) for k,v in value.items() if k not in PRIVATE_KEYS}
        if out.get('abstract') and not pubmed_abstract(out):
            out['abstract']='';out['abstract_withheld']=True
        if isinstance(out.get('journal'),str) and A.snippet_like(out['journal']): out['journal']=''
        link=out.get('source_url')
        if isinstance(link,str) and (A.WITHHELD in link or not link.startswith('https://')): del out['source_url']
        return out
    return clean(value) if isinstance(value,str) else value

def public_row(row,clean=None):
    """The Aphasia overlay committed to Git: the public-safe projection, then no abstract at all
    (PubMed's included) and authors as the register's string."""
    safe=public_safe(row,clean or A.redactor())
    out={k:v for k,v in safe.items() if k not in PRIVATE_FIELDS}
    out['authors']=', '.join(A.as_authors(safe.get('authors')))[:400]
    return {k:v for k,v in out.items() if v not in (None,'',[])}

def candidate_row(row,chapter):
    """screening-candidates.json: the shape shared with the PDF collector and local screening."""
    authors=A.as_authors(row.get('authors'))
    out=dict(id=row['id'],chapter=chapter,title=row.get('title') or '',authors=authors,
             first_author=str(row.get('first_author') or (A.family_name(authors[0]) if authors else '')),year=row.get('year'),
             doi=A.clean_doi(row.get('doi')),pmid=A.clean_pmid(row.get('pmid')),journal=row.get('journal') or '',abstract=row.get('abstract') or '',
             sources=row.get('sources') or [],discovered_at=row['discovered_at'],discovery_run=row['discovery_run'])
    out.update({k:row[k] for k in ('abstract_source','identity_conflict','identifier_conflict','ambiguous_match','accessions','recovered_from_run') if row.get(k)})
    return out

def register(chapter,r2,root):
    if chapter=='aphasia': return S.load_candidates(root)
    manifest=r2.get('screening/records.json')
    if not manifest or not manifest.get('chunks'): raise RuntimeError(f'{chapter}: existing register unavailable')
    rows=[]
    for chunk in manifest['chunks']:
        part=r2.get('screening/'+chunk)
        if not isinstance(part,list): raise RuntimeError(f'{chapter}: missing chunk {chunk}')
        rows.extend(part)
    return rows

def search_identity(query,run_id):
    return query.get('id') or f'monthly-{run_id}-{query["strategy"]}'

def monitoring_count(query):
    # Full reconciliation includes papers already counted in the historical register.
    # Only its newly admitted records contribute additional PRISMA occurrences.
    return (query.get('reconciled_added') if query.get('reconciliation') else query.get('new_unique')) or 0

def delivered_searches(history,chapter):
    """Successful search rows of a chapter, newest run first, each saved-alert batch once."""
    seen=set()
    for run in history['runs']:
        for query in run['chapters'].get(chapter,{}).get('searches',[]):
            if query.get('status') not in ('complete','partial') and not (query.get('status')=='baseline' and query.get('reconciliation')): continue
            sid=search_identity(query,run['run_id'])
            if sid in seen: continue
            seen.add(sid);yield sid,query

def same_assigned(old,other):
    """Whether a privately stored monthly record and the register record that holds its id are
    two representations of one record. Identifiers decide when both sides have them. Failing
    that, shared discovery provenance (the same search and record) is enough, and so is an
    equal title of any length: short, non-Latin and title-only records must not look like a
    collision on the next delivery. Only a different paper is a collision."""
    if match_kind(old,other) or A.source_keys(old)&A.source_keys(other): return True
    return not _conflict(old,other) and bool(_title(old)) and _title(old)==_title(other)

def unpublished(root=ROOT,storage=R2):
    """How many records an earlier run stored in the private buckets without its delivery commit
    reaching main (its run id is absent from the published history). They are delivered by the
    next delivery, whatever its kind."""
    finalized={str(r['run_id']) for r in read(root/'explorer/monthly-search.json',{'runs':[]})['runs']}
    return sum(1 for bucket in BUCKETS.values() for r in storage(bucket).get('monthly/records.json',[]) or []
               if r.get('discovery_run') and str(r['discovery_run']) not in finalized)

def deliver(output,run_id,root=ROOT,storage=R2,kind='full',alerts_file=None,alerts_report=None):
    alerts=read(alerts_report or output/'alerts-report.json',{})
    if kind=='alerts' and not alerts.get('pending') and not unpublished(root,storage):
        print('No saved-alert messages are pending; nothing to deliver.');return None
    if kind=='alerts' and not alerts.get('searches') and not alerts.get('quarantined') and not alerts.get('failed') and not unpublished(root,storage):
        # Only vendor notices about an alert, or copies of mail already delivered: there is no
        # search to record. No run is added to Coverage and no tracked file changes; the two
        # files the later workflow steps read are written, and `archive` then files the mail.
        note=f'{alerts.get("pending",0)} saved-alert messages needed no delivery ({alerts.get("administrative",0)} administrative vendor notices; the rest were already delivered).'
        write(output/'screening-candidates.json',[])
        (output/'summary.txt').write_text(f'Saved alerts: no search results to deliver. {note}\nNo coverage entry or screening record was added; the messages are filed.\n')
        print(note);return None
    staged=read(alerts_file or output/'alert-candidates.json',[])
    pubmed=kind!='alerts'
    candidates=(read(output/'candidates.json',[]) if pubmed else [])+staged
    report=(read(output/'report.json',[]) if pubmed else [])+list(alerts.get('searches') or [])
    for query in report:
        query.setdefault('id',search_identity(query,run_id))
    # Search metadata must survive a failed publication as well as its candidate records.
    # Preserve stable original search IDs when a later daily run recovers those records.
    metadata=storage(PRIVATE_BUCKET)
    metadata_key=f'monthly/runs/{run_id}/searches.json'
    known={q['id'] for q in report}
    for query in metadata.get(metadata_key,[]) or []:
        if query['id'] not in known:
            report.append(dict(query));known.add(query['id'])
    metadata.put(metadata_key,report)
    dates=[r['date'] for r in report if r.get('date') and not r.get('alert_id')]+([alerts['collected_at']] if alerts.get('collected_at') else [])
    date=max(dates,key=when) if dates else dt.datetime.now(dt.timezone.utc).isoformat()
    # Every configured feed address, so none can reach Git whatever its path looks like.
    clean=A.redactor(A.feed_addresses(storage(PRIVATE_BUCKET)).values())
    history=read(root/'explorer/monthly-search.json',{'runs':[]})
    # Runs whose delivery commit reached main. This checkout is main, so a run that stored its
    # records privately and then failed to push is absent here.
    finalized={str(r['run_id']) for r in history['runs']}-{str(run_id)}
    summaries={};delivered={}
    for chapter,bucket in BUCKETS.items():
        r2=storage(bucket);previous=r2.get('monthly/records.json',[])
        pending=[r for r in previous if r.get('discovery_run') and str(r['discovery_run']) not in finalized]
        source_ids={s.get('search') for r in pending for s in r.get('sources',[])}
        for original in sorted({str(r['discovery_run']) for r in pending}):
            for query in metadata.get(f'monthly/runs/{original}/searches.json',[]) or []:
                sid=search_identity(query,original)
                # Reconciliation counts can be reconstructed from admitted records. An old
                # incremental new_unique count also includes rows already in the baseline;
                # replaying it here alongside a fresh delta would count those hits twice.
                recoverable=query.get('reconciliation') or query.get('alert_id')
                if recoverable and query.get('chapter')==chapter and sid in source_ids and sid not in known:
                    report.append(dict(query,id=sid));known.add(sid)
        existing=register(chapter,r2,root)
        by_id={r['id']:r for r in existing}
        committed={r['id'] for r in read(root/'screening/monthly-candidates.json',[])} if chapter=='aphasia' else None
        for old in previous:
            other=by_id.get(old['id'])
            if other is None or same_assigned(old,other): continue
            if committed is None or old['id'] in committed:
                raise RuntimeError('Candidate ID was concurrently assigned to another paper; delivery stopped')
            # Delivered privately but never committed, and the register has since used the ID:
            # no decision can refer to it yet, so the monthly record takes the next free ID.
            old['renumbered_from']=old['id'];old['id']=S.next_id(existing+previous)
        ids={r['id'] for r in previous}
        incoming=[r for r in candidates if r['chapter']==chapter]
        _,added=merge([r for r in existing if r['id'] not in ids]+previous,incoming,chapter,run_id,date)
        monthly=previous+added
        # Delivered by this run: admitted now, or admitted by an earlier run that never reached
        # main. Without the second part a retry under a new run id would leave those records in
        # the private bucket only, outside screening-candidates.json, the PDF search and the counts.
        current={}
        for r in monthly:
            if not r.get('discovery_run') or str(r['discovery_run']) in finalized: continue
            if str(r['discovery_run'])!=str(run_id):
                r['recovered_from_run']=str(r['discovery_run']);r['discovery_run']=str(run_id)
            current.setdefault(r['id'],r)
        for rid,r in current.items(): delivered.setdefault(rid,candidate_row(r,chapter))
        counted=set()
        reconciliation=[q for q in report if q.get('chapter')==chapter and q.get('reconciliation')]
        # A fresh full retry can rediscover the same not-yet-published records. Credit their
        # original searches first, once per strategy, rather than counting both run IDs.
        reconciliation.sort(key=lambda q: (not q.get('reconciled_added'), search_identity(q,run_id)==f'monthly-{run_id}-{q["strategy"]}'))
        for query in reconciliation:
            search_id=search_identity(query,run_id)
            admitted={r['id'] for r in current.values() if any(s.get('search')==search_id for s in r.get('sources',[]))}
            query['reconciled_added']=sum((query['strategy'],rid) not in counted for rid in admitted)
            counted.update((query['strategy'],rid) for rid in admitted)
        # Write recovered metadata before changing discovery_run in the private records: a
        # second failed publication must still leave the next retry its original provenance.
        metadata.put(metadata_key,report)
        r2.put('monthly/records.json',monthly)
        if chapter=='aphasia':
            write(root/'screening/monthly-candidates.json',[public_row(r,clean) for r in monthly])
        unique=len(collapse([prepare(r) for r in incoming]))
        summaries[chapter]=dict(added=len(current),already_present=max(0,unique-len(current)),total_added=len(monthly),searches=[r for r in report if r['chapter']==chapter])
    delivered=A.withhold(list(delivered.values()),clean)
    summary=dict(run_id=str(run_id),kind=kind,date=date,month=when(date).astimezone(ZoneInfo('Australia/Brisbane')).strftime('%Y-%m'),chapters=summaries,
                 added=sum(s['added'] for s in summaries.values()),failed_searches=sum(r.get('status')=='failed' for r in report),scope=SCOPE)
    if alerts:
        names={r['alert_id']:r['alert_name'] for r in alerts.get('searches') or []}
        summary['alerts']=dict(processed=alerts.get('processed',0),records=alerts.get('records',0),quarantined=alerts.get('quarantined',0),
                               failed=alerts.get('failed',0),truncated=[names.get(a,a) for a in alerts.get('truncated') or []])
    summary=public_safe(summary,clean)
    for earlier in history['runs']:
        if earlier['run_id']==str(run_id):
            for chapter,part in earlier['chapters'].items():
                if part.get('pdf') and chapter in summaries: summary['chapters'][chapter]['pdf']=part['pdf']
    history['runs']=[summary]+[r for r in history['runs'] if r['run_id']!=str(run_id)]
    registry_root=root if (root/A.REGISTRY).exists() else ROOT
    registry,policy=A.load_registry(registry_root),A.load_policy(registry_root)
    history['alerts']=A.public_registry(registry)
    # Common-core audit on what has actually been delivered: a draft, unset, expired or absent
    # core database is named in the scope of this run, on Coverage and in the email.
    ran,received=A.history_evidence(history)
    required=[(chapter,sid) for chapter,found in policy['pubmed_searches'].items() for sid in found]
    history['coverage']=A.coverage_audit(registry,policy,{key:ran.get(key,'not_run') for key in required},received,when(date).date().isoformat())
    summary['scope']=' '.join([SCOPE,*A.coverage_lines(history['coverage'])])
    if any(r.get('reconciliation') for r in report):
        summary['scope']+=' This run reconciles previously seen PubMed results against the KB. Added papers may predate monitoring; they are newly queued, not necessarily newly published.'
    strategies=S.load_strategies(root);searches=[]
    for sid,query in delivered_searches(history,'aphasia'):
        try: targets=list(S.strategy(strategies,query['strategy']).get('for') or [])
        except KeyError: targets=[]
        alert=bool(query.get('alert_id'))
        searches.append(dict(id=sid,database=query['database'] if alert else 'pubmed',date=query['date'][:10],strategy=query['strategy'],
            query=query.get('query',''),hits=query.get('hits'),retrieved=monitoring_count(query),**({'for':targets} if targets else {}),
            notes=('Saved-alert monitoring: retrieved counts the records this alert delivered'+(' (partial: a full export is still needed).' if query.get('truncated') else '.')) if alert
                  else 'Baseline reconciliation: retrieved counts newly admitted records after matching the existing KB.' if query.get('reconciliation') else 'Incremental monitoring: retrieved counts newly detected PMIDs, not the full re-query.'))
    # Everything committed to Git goes through the public-safe projection.
    write(root/'screening/monthly-searches.json',public_safe(searches,clean))
    for chapter,bucket in BUCKETS.items():
        occurrences=sum(monitoring_count(query) for _,query in delivered_searches(history,chapter))
        storage(bucket).put('monthly/progress.json',dict(records=occurrences,added=summaries[chapter]['total_added']))
    write(root/'explorer/monthly-search.json',public_safe(history,clean));write(output/'delivery.json',summary);write(output/'screening-candidates.json',delivered)
    # The complete copy, licensed abstracts included, lives only in the private bucket.
    storage(PRIVATE_BUCKET).put(f'monthly/runs/{run_id}/screening-candidates.json',delivered)
    noted=summary.get('alerts') or {}
    (output/'summary.txt').write_text(clean('\n'.join([f'Monthly search update: {date}',f'{summary["added"]} new papers added to screening.',
        *[f'{ch}: {s["added"]} added; {s["already_present"]} already present.' for ch,s in summaries.items()],
        f'{summary["failed_searches"]} searches failed; successful searches were delivered.',
        *([f'Saved alerts: {noted.get("processed",0)} delivered; {noted.get("quarantined",0)} quarantined; {noted.get("failed",0)} feeds failed.'] if alerts else []),
        *[f'Partial alert, full export needed: {name}' for name in noted.get('truncated',[])],
        summary['scope'],'New papers are prioritised for title/abstract screening. Human decisions are unchanged.',f'https://github.com/micmas/stroke-aphasia-kb/actions/runs/{run_id}']))+'\n')
    return summary

def attach_pdf_summary(path,run_id,root=ROOT):
    """Record the open-access PDF counts of one run on Coverage. No-op when the run is absent."""
    history=read(root/'explorer/monthly-search.json',{'runs':[]});found=read(Path(path),None)
    run=next((r for r in history['runs'] if r['run_id']==str(run_id)),None)
    if run is None or not found: return False
    before=json.dumps(run,sort_keys=True)
    for chapter,counts in (found.get('chapters') or {}).items():
        if chapter in run['chapters']: run['chapters'][chapter]['pdf']={k:int(counts.get(k) or 0) for k in PDF_COUNTS}
    run['pdf_updated']=found.get('updated')
    if json.dumps(run,sort_keys=True)==before: return False
    write(root/'explorer/monthly-search.json',history);return True

def configured_feeds(storage=R2,environ=os.environ):
    """Every private feed address a run may have met: the private bucket (when this process can
    reach it) and the Actions secret. A bucket that cannot be read raises, so nothing is uploaded."""
    reachable=environ.get('CLOUDFLARE_ACCOUNT_ID') and (environ.get('CLOUDFLARE_API_TOKEN') or environ.get('STROKE_KB_WRANGLER'))
    feeds=dict(storage(PRIVATE_BUCKET).get(A.FEEDS,{}) or {}) if reachable else {}
    if environ.get('ALERT_RSS_FEEDS'): feeds.update(json.loads(environ['ALERT_RSS_FEEDS']))
    return [address for address in feeds.values() if address]

def sanitize(folder,feeds=()):
    """Make a results folder safe for a public artifact, with the same projection as the Git
    overlay (public_safe): only PubMed abstracts stay; licensed or alert-derived abstracts and
    snippets, raw messages/exports and every feed address are removed."""
    clean=A.redactor(feeds);changed=0
    for path in sorted(p for p in Path(folder).rglob('*') if p.is_file()):
        if path.suffix.lower() not in ('.json','.txt'):
            path.unlink();changed+=1;continue
        text=path.read_text()
        fixed=json.dumps(public_safe(json.loads(text),clean),ensure_ascii=False,indent=2)+'\n' if path.suffix.lower()=='.json' else clean(text)
        if fixed!=text: path.write_text(fixed);changed+=1
    return changed

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--output',type=Path);p.add_argument('--run-id')
    p.add_argument('--kind',choices=('full','alerts'),default='full')
    p.add_argument('--alerts-file',type=Path);p.add_argument('--alerts-report',type=Path)
    p.add_argument('--attach-pdf-summary',type=Path);p.add_argument('--sanitize-artifact',type=Path)
    p.add_argument('--unpublished',action='store_true',help='print how many privately stored records still await a delivery commit')
    a=p.parse_args()
    if a.unpublished: print(unpublished())
    elif a.sanitize_artifact: print(f'{sanitize(a.sanitize_artifact,configured_feeds())} files sanitised for upload.')
    elif a.attach_pdf_summary:
        if not a.run_id: p.error('--attach-pdf-summary needs --run-id')
        print('PDF counts attached.' if attach_pdf_summary(a.attach_pdf_summary,a.run_id) else 'No delivered run to attach PDF counts to; nothing changed.')
    else:
        if not a.output or not a.run_id: p.error('--output and --run-id are required')
        deliver(a.output,a.run_id,kind=a.kind,alerts_file=a.alerts_file,alerts_report=a.alerts_report)
