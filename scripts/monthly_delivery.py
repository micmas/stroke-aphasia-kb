#!/usr/bin/env python3
"""Deliver references; private abstracts stay in R2 and decisions are unchanged."""
import argparse
import datetime as dt
from zoneinfo import ZoneInfo
import hashlib
import json
from pathlib import Path
import screening as S
from collect_open_access import R2
from build_dysphagia_staging import norm
ROOT = Path(__file__).resolve().parents[1]
BUCKETS = {'aphasia':'stroke-aphasia-kb-pdfs','dysphagia':'dysphagia-kb-private','practice':'stroke-kb-practice-private'}
def read(path, default):
    return json.loads(path.read_text()) if path.exists() else default
def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n')
def matches(a,b):
    if any(a.get(k) and b.get(k) and str(a[k]).lower()!=str(b[k]).lower() for k in ('doi','pmid')):
        return False
    if any(a.get(k) and b.get(k) and str(a[k]).lower()==str(b[k]).lower() for k in ('doi','pmid')):
        return True
    def key(r):
        authors=r.get('authors') or []
        first=authors[0] if isinstance(authors,list) and authors else r.get('first_author','')
        return (norm(r.get('title','')),str(r.get('year') or ''),norm(first))
    return all(key(a)) and key(a)==key(b)
def merge(existing,incoming,chapter,run_id,date):
    result=list(existing); added=[]
    for row in incoming:
        if any(matches(row,old) for old in result): continue
        rid=S.next_id(result) if chapter=='aphasia' else ('DYS-' if chapter=='dysphagia' else 'PLE-')+hashlib.sha256(('monthly:pubmed:'+str(row['pmid'])).encode()).hexdigest()[:16]
        if any(old['id']==rid for old in result): raise ValueError('Monthly candidate ID collision')
        sources=[dict(s,search=f'monthly-{run_id}-{s["strategy"]}',file=f'pubmed/monthly/{run_id}',record=row['pmid'],date=date) for s in row['sources']]
        item=dict(row,id=rid,sources=sources,discovered_at=date,discovery_run=str(run_id))
        item.pop('chapter',None);result.append(item);added.append(item)
    return result,added

def deliver(output,run_id,root=ROOT,storage=R2):
    candidates=read(output/'candidates.json',[]);report=read(output/'report.json',[])
    date=max(r['date'] for r in report if r.get('date'));summaries={};delivered=[]
    for chapter,bucket in BUCKETS.items():
        r2=storage(bucket);previous=r2.get('monthly/records.json',[])
        if chapter=='aphasia': existing=S.load_candidates(root)
        else:
            manifest=r2.get('screening/records.json')
            if not manifest or not manifest.get('chunks'): raise RuntimeError(f'{chapter}: existing register unavailable')
            existing=[]
            for chunk in manifest['chunks']:
                rows=r2.get('screening/'+chunk)
                if not isinstance(rows,list): raise RuntimeError(f'{chapter}: missing chunk {chunk}')
                existing.extend(rows)
        by_id={r['id']:r for r in existing}
        for old in previous:
            if old['id'] in by_id and not matches(old,by_id[old['id']]):
                raise RuntimeError('Candidate ID was concurrently assigned to another paper; delivery stopped')
        ids=set(by_id);existing.extend(r for r in previous if r['id'] not in ids)
        incoming=[r for r in candidates if r['chapter']==chapter]
        _,added=merge(existing,incoming,chapter,run_id,date)
        monthly=previous+added
        current=[r for r in monthly if r.get('discovery_run')==str(run_id)]
        delivered.extend(dict(r,chapter=chapter) for r in current)
        r2.put('monthly/records.json',monthly)
        if chapter=='aphasia':
            public=[{k:v for k,v in r.items() if k not in ('abstract','stage','suggestion')} for r in monthly]
            write(root/'screening/monthly-candidates.json',public)
        summaries[chapter]=dict(added=len(current),already_present=max(0,len(incoming)-len(current)),total_added=len(monthly),searches=[r for r in report if r['chapter']==chapter])
    summary=dict(run_id=str(run_id),date=date,month=dt.datetime.fromisoformat(date).astimezone(ZoneInfo('Australia/Brisbane')).strftime('%Y-%m'),chapters=summaries,added=sum(s['added'] for s in summaries.values()),failed_searches=sum(r['status']=='failed' for r in report),scope='PubMed imports only. Subscription database email alerts are not automatically imported. Added means new screening candidates, not included studies or approved findings.')
    history=read(root/'explorer/monthly-search.json',{'runs':[]})
    history['runs']=[summary]+[r for r in history['runs'] if r['run_id']!=str(run_id)]
    searches=[]
    for run in history['runs']:
        for chapter,part in run['chapters'].items():
            if chapter!='aphasia': continue
            for query in part['searches']:
                if query.get('status')!='complete': continue
                searches.append(dict(id=f'monthly-{run["run_id"]}-{query["strategy"]}',database='pubmed',
                    date=query['date'][:10],strategy=query['strategy'],query=query.get('query',''),
                    hits=query.get('hits'),retrieved=query.get('new_unique',0),
                    notes='Incremental monitoring: retrieved counts newly detected PMIDs, not the full re-query.'))
    write(root/'screening/monthly-searches.json',searches)
    for chapter,bucket in BUCKETS.items():
        occurrences=sum(q.get('new_unique') or 0 for run in history['runs'] for q in run['chapters'][chapter]['searches'] if q.get('status')=='complete')
        storage(bucket).put('monthly/progress.json',dict(records=occurrences,added=summaries[chapter]['total_added']))
    write(root/'explorer/monthly-search.json',history);write(output/'delivery.json',summary);write(output/'screening-candidates.json',delivered)
    (output/'summary.txt').write_text('\n'.join([f'Monthly search update: {date}',f'{summary["added"]} new papers added to screening.',*[f'{ch}: {s["added"]} added; {s["already_present"]} already present.' for ch,s in summaries.items()],f'{summary["failed_searches"]} searches failed; successful searches were delivered.',summary['scope'],'New papers are prioritised for title/abstract screening. Human decisions are unchanged.',f'https://github.com/micmas/stroke-aphasia-kb/actions/runs/{run_id}'])+'\n')
    return summary
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--run-id',required=True)
    a=p.parse_args();deliver(a.output,a.run_id)
