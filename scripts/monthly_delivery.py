#!/usr/bin/env python3
"""Deliver monthly references to screening; private abstracts stay in R2 and decisions are unchanged.

    monthly_delivery.py --output monthly-results --run-id ID [--kind full|alerts]
    monthly_delivery.py --attach-pdf-summary monthly-results/pdf-summary.json --run-id ID
    monthly_delivery.py --sanitize-artifact monthly-results

`full` delivers the PubMed re-queries plus any staged saved-alert records; `alerts`
delivers staged alert records only and does nothing when none are pending.
"""
import argparse
import datetime as dt
from zoneinfo import ZoneInfo
import hashlib
import json
import re
from pathlib import Path
import screening as S
from collect_open_access import R2
import monthly_alerts as A
ROOT = Path(__file__).resolve().parents[1]
BUCKETS = {'aphasia':'stroke-aphasia-kb-pdfs','dysphagia':'dysphagia-kb-private','practice':'stroke-kb-practice-private'}
PRIVATE_BUCKET = 'stroke-aphasia-kb-pdfs'
PREFIXES = {'dysphagia':'DYS-','practice':'PLE-'}
PRIVATE_FIELDS = ('abstract','abstract_truncated','stage','suggestion','chapter')
SCOPE = ('PubMed is re-queried monthly. Saved Scopus, Embase, Web of Science and EBSCOhost alerts are imported when their '
         'emails, feeds or exports arrive. Added means new screening candidates, not included studies or approved findings.')
PDF_COUNTS = ('attempted','available','not_found','retry','excluded')
FEED_ADDRESS = re.compile(r'https?://[^\s"<>]*/rss/[^\s"<>]*', re.I)
def read(path, default):
    return json.loads(path.read_text()) if path.exists() else default
def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n')
def when(text):
    return dt.datetime.fromisoformat(str(text).replace('Z','+00:00'))

def matches(a,b):
    """Same paper? A shared DOI or PMID decides; otherwise the normalised title, with no
    conflicting identifier, year or first-author family name. A side that lacks year or
    author (a title-only alert record) still matches on a title of 25+ characters."""
    ids=[(A.clean_doi(a.get('doi')),A.clean_doi(b.get('doi'))),(str(a.get('pmid') or '').strip(),str(b.get('pmid') or '').strip())]
    if any(x and y and x!=y for x,y in ids): return False
    if any(x and x==y for x,y in ids): return True
    title=S.norm_title(a.get('title'))
    if not title or title!=S.norm_title(b.get('title')): return False
    years=A.clean_year(a.get('year')),A.clean_year(b.get('year'))
    if all(years) and years[0]!=years[1]: return False
    agree=A.surnames_agree(a,b)
    if agree is False: return False
    return (all(years) and agree is True) or len(title)>=25

class Index:
    """Finds the register record an incoming row matches without comparing every pair."""
    def __init__(self,rows=()):
        self.tables=({},{},{})
        for row in rows: self.add(row)
    @staticmethod
    def keys(row):
        return A.clean_doi(row.get('doi')),str(row.get('pmid') or '').strip(),S.norm_title(row.get('title'))
    def add(self,row):
        for table,key in zip(self.tables,self.keys(row)):
            if key and not any(old is row for old in table.setdefault(key,[])): table[key].append(row)
    def find(self,row):
        for table,key in zip(self.tables,self.keys(row)):
            for old in table.get(key,[]) if key else []:
                if matches(row,old): return old
        return None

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

def collapse(rows):
    """One row per paper within a batch: sources are united, gaps filled, the best abstract kept."""
    out,index=[],Index()
    for row in rows:
        old=index.find(row)
        if old is None:
            out.append(row);index.add(row);continue
        old['sources'].extend(s for s in row['sources'] if s not in old['sources'])
        if _rank(row)>_rank(old):
            old['abstract']=row['abstract']
            for key in ('abstract_source','abstract_truncated'):
                old.pop(key,None)
                if row.get(key): old[key]=row[key]
        for key in ('doi','pmid','journal','year','accession','accession_database','authors','first_author'):
            if not old.get(key) and row.get(key): old[key]=row[key]
        index.add(old)
    return out

def identity(row):
    """Deterministic identity of a new monthly record, whatever database reported it."""
    if row.get('pmid'): return 'monthly:pubmed:'+str(row['pmid'])
    if row.get('doi'): return 'monthly:doi:'+row['doi']
    if row.get('accession'): return f'monthly:{row.get("accession_database") or "alert"}:{row["accession"]}'
    return f'monthly:title:{S.norm_title(row.get("title"))}|{row.get("year") or ""}|{A.first_author(row)}'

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
    sources; its decisions, and every record of the ordinary register, are left untouched."""
    result=list(existing);added=[];index=Index(result);taken={r['id'] for r in result}
    for row in collapse([prepare(r) for r in incoming]):
        sources=[provenance(s,row,run_id,date) for s in row['sources']]
        old=index.find(row)
        if old is not None:
            if old.get('discovery_run'):
                known={(s.get('search'),str(s.get('record'))) for s in old.get('sources') or []}
                old.setdefault('sources',[]).extend(s for s in sources if (s.get('search'),str(s.get('record'))) not in known)
            continue
        rid,conflict=new_id(chapter,row,taken)
        item=dict(row,id=rid,sources=sources,discovered_at=date,discovery_run=str(run_id))
        if conflict: item['identity_conflict']=True
        item.pop('chapter',None);result.append(item);added.append(item);index.add(item);taken.add(rid)
    return result,added

def public_row(row):
    """The Aphasia overlay committed to Git: no abstract; authors as the register's string."""
    out={k:v for k,v in row.items() if k not in PRIVATE_FIELDS}
    out['authors']=', '.join(A.as_authors(row.get('authors')))[:400]
    return {k:v for k,v in out.items() if v not in (None,'',[])}

def candidate_row(row,chapter):
    """screening-candidates.json: the shape shared with the PDF collector and local screening."""
    authors=A.as_authors(row.get('authors'))
    out=dict(id=row['id'],chapter=chapter,title=row.get('title') or '',authors=authors,
             first_author=str(row.get('first_author') or (A.family_name(authors[0]) if authors else '')),year=row.get('year'),
             doi=A.clean_doi(row.get('doi')),pmid=A.clean_pmid(row.get('pmid')),journal=row.get('journal') or '',abstract=row.get('abstract') or '',
             sources=row.get('sources') or [],discovered_at=row['discovered_at'],discovery_run=row['discovery_run'])
    out.update({k:row[k] for k in ('abstract_source','identity_conflict','identifier_conflict') if row.get(k)})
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

def delivered_searches(history,chapter):
    """Successful search rows of a chapter, newest run first, each saved-alert batch once."""
    seen=set()
    for run in history['runs']:
        for query in run['chapters'].get(chapter,{}).get('searches',[]):
            if query.get('status') not in ('complete','partial'): continue
            sid=query.get('id') if query.get('alert_id') else f'monthly-{run["run_id"]}-{query["strategy"]}'
            if sid in seen: continue
            seen.add(sid);yield sid,query

def deliver(output,run_id,root=ROOT,storage=R2,kind='full',alerts_file=None,alerts_report=None):
    alerts=read(alerts_report or output/'alerts-report.json',{})
    if kind=='alerts' and not alerts.get('pending'):
        print('No saved-alert messages are pending; nothing to deliver.');return None
    staged=read(alerts_file or output/'alert-candidates.json',[])
    pubmed=kind!='alerts'
    candidates=(read(output/'candidates.json',[]) if pubmed else [])+staged
    report=(read(output/'report.json',[]) if pubmed else [])+list(alerts.get('searches') or [])
    dates=[r['date'] for r in report if r.get('date') and not r.get('alert_id')]+([alerts['collected_at']] if alerts.get('collected_at') else [])
    date=max(dates,key=when) if dates else dt.datetime.now(dt.timezone.utc).isoformat()
    summaries={};delivered=[]
    for chapter,bucket in BUCKETS.items():
        r2=storage(bucket);previous=r2.get('monthly/records.json',[])
        existing=register(chapter,r2,root)
        by_id={r['id']:r for r in existing}
        committed={r['id'] for r in read(root/'screening/monthly-candidates.json',[])} if chapter=='aphasia' else None
        for old in previous:
            other=by_id.get(old['id'])
            if other is None or matches(old,other): continue
            if committed is None or old['id'] in committed:
                raise RuntimeError('Candidate ID was concurrently assigned to another paper; delivery stopped')
            # Delivered privately but never committed, and the register has since used the ID:
            # no decision can refer to it yet, so the monthly record takes the next free ID.
            old['renumbered_from']=old['id'];old['id']=S.next_id(existing+previous)
        ids={r['id'] for r in previous}
        incoming=[r for r in candidates if r['chapter']==chapter]
        _,added=merge([r for r in existing if r['id'] not in ids]+previous,incoming,chapter,run_id,date)
        monthly=previous+added
        current=[r for r in monthly if r.get('discovery_run')==str(run_id)]
        delivered.extend(candidate_row(r,chapter) for r in current)
        r2.put('monthly/records.json',monthly)
        if chapter=='aphasia':
            write(root/'screening/monthly-candidates.json',[public_row(r) for r in monthly])
        unique=len(collapse([prepare(r) for r in incoming]))
        summaries[chapter]=dict(added=len(current),already_present=max(0,unique-len(current)),total_added=len(monthly),searches=[r for r in report if r['chapter']==chapter])
    summary=dict(run_id=str(run_id),kind=kind,date=date,month=when(date).astimezone(ZoneInfo('Australia/Brisbane')).strftime('%Y-%m'),chapters=summaries,
                 added=sum(s['added'] for s in summaries.values()),failed_searches=sum(r.get('status')=='failed' for r in report),scope=SCOPE)
    if alerts:
        names={r['alert_id']:r['alert_name'] for r in alerts.get('searches') or []}
        summary['alerts']=dict(processed=alerts.get('processed',0),records=alerts.get('records',0),quarantined=alerts.get('quarantined',0),
                               failed=alerts.get('failed',0),truncated=[names.get(a,a) for a in alerts.get('truncated') or []])
    history=read(root/'explorer/monthly-search.json',{'runs':[]})
    for earlier in history['runs']:
        if earlier['run_id']==str(run_id):
            for chapter,part in earlier['chapters'].items():
                if part.get('pdf') and chapter in summaries: summaries[chapter]['pdf']=part['pdf']
    history['runs']=[summary]+[r for r in history['runs'] if r['run_id']!=str(run_id)]
    history['alerts']=A.public_registry(A.load_registry(root if (root/A.REGISTRY).exists() else ROOT))
    strategies=S.load_strategies(root);searches=[]
    for sid,query in delivered_searches(history,'aphasia'):
        try: targets=list(S.strategy(strategies,query['strategy']).get('for') or [])
        except KeyError: targets=[]
        alert=bool(query.get('alert_id'))
        searches.append(dict(id=sid,database=query['database'] if alert else 'pubmed',date=query['date'][:10],strategy=query['strategy'],
            query=query.get('query',''),hits=query.get('hits'),retrieved=query.get('new_unique') or 0,**({'for':targets} if targets else {}),
            notes=('Saved-alert monitoring: retrieved counts the records this alert delivered'+(' (partial: a full export is still needed).' if query.get('truncated') else '.')) if alert
                  else 'Incremental monitoring: retrieved counts newly detected PMIDs, not the full re-query.'))
    write(root/'screening/monthly-searches.json',searches)
    for chapter,bucket in BUCKETS.items():
        occurrences=sum(query.get('new_unique') or 0 for _,query in delivered_searches(history,chapter))
        storage(bucket).put('monthly/progress.json',dict(records=occurrences,added=summaries[chapter]['total_added']))
    write(root/'explorer/monthly-search.json',history);write(output/'delivery.json',summary);write(output/'screening-candidates.json',delivered)
    # The complete copy, licensed abstracts included, lives only in the private bucket.
    storage(PRIVATE_BUCKET).put(f'monthly/runs/{run_id}/screening-candidates.json',delivered)
    noted=summary.get('alerts') or {}
    (output/'summary.txt').write_text('\n'.join([f'Monthly search update: {date}',f'{summary["added"]} new papers added to screening.',
        *[f'{ch}: {s["added"]} added; {s["already_present"]} already present.' for ch,s in summaries.items()],
        f'{summary["failed_searches"]} searches failed; successful searches were delivered.',
        *([f'Saved alerts: {noted.get("processed",0)} delivered; {noted.get("quarantined",0)} quarantined; {noted.get("failed",0)} feeds failed.'] if alerts else []),
        *[f'Partial alert, full export needed: {name}' for name in noted.get('truncated',[])],
        summary['scope'],'New papers are prioritised for title/abstract screening. Human decisions are unchanged.',f'https://github.com/micmas/stroke-aphasia-kb/actions/runs/{run_id}'])+'\n')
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

def pubmed_abstract(row):
    if row.get('abstract_source'): return row['abstract_source']=='pubmed'
    sources=row.get('sources') or []
    return bool(sources) and all(isinstance(s,dict) and s.get('database')=='pubmed' for s in sources)

def _scrub(value):
    if isinstance(value,list): return [_scrub(v) for v in value]
    if isinstance(value,dict):
        out={k:_scrub(v) for k,v in value.items() if k not in ('message_key','snippet')}
        if out.get('abstract') and not pubmed_abstract(out):
            out['abstract']='';out['abstract_withheld']=True
        return out
    return FEED_ADDRESS.sub('[private feed address withheld]',value) if isinstance(value,str) else value

def sanitize(folder):
    """Make a results folder safe for a public artifact: only PubMed abstracts stay; licensed
    or alert-derived abstracts, raw messages/exports and feed addresses are removed."""
    changed=0
    for path in sorted(p for p in Path(folder).rglob('*') if p.is_file()):
        if path.suffix.lower() not in ('.json','.txt'):
            path.unlink();changed+=1;continue
        text=path.read_text()
        clean=json.dumps(_scrub(json.loads(text)),ensure_ascii=False,indent=2)+'\n' if path.suffix.lower()=='.json' else FEED_ADDRESS.sub('[private feed address withheld]',text)
        if clean!=text: path.write_text(clean);changed+=1
    return changed

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--output',type=Path);p.add_argument('--run-id')
    p.add_argument('--kind',choices=('full','alerts'),default='full')
    p.add_argument('--alerts-file',type=Path);p.add_argument('--alerts-report',type=Path)
    p.add_argument('--attach-pdf-summary',type=Path);p.add_argument('--sanitize-artifact',type=Path)
    a=p.parse_args()
    if a.sanitize_artifact: print(f'{sanitize(a.sanitize_artifact)} files sanitised for upload.')
    elif a.attach_pdf_summary:
        if not a.run_id: p.error('--attach-pdf-summary needs --run-id')
        print('PDF counts attached.' if attach_pdf_summary(a.attach_pdf_summary,a.run_id) else 'No delivered run to attach PDF counts to; nothing changed.')
    else:
        if not a.output or not a.run_id: p.error('--output and --run-id are required')
        deliver(a.output,a.run_id,kind=a.kind,alerts_file=a.alerts_file,alerts_report=a.alerts_report)
