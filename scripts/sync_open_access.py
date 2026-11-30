#!/usr/bin/env python3
"""Copy kept, licensed PDFs into local incoming folders; never overwrite working sources."""
from __future__ import annotations
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import unicodedata
import collect_open_access as oa

STAGES=('title_abstract','full_text')
SETTLED={'downloaded','already_synced','already_in_papers','working_source_present','local_copy_changed'}

def fingerprint(record,status,decisions):
    """Changes to selection or the collected copy matter; routine check timestamps do not."""
    local=[d for d in record.get('screening',[]) if d.get('stage') in STAGES and not d.get('role')]
    remote=[d for d in decisions if d.get('stage') in STAGES]
    source=status.get('source') or {}
    value={'record':{k:record.get(k) for k in ('id','key','pdf_file','duplicate_of')},
           'local':local,'remote':sorted(remote,key=lambda d:json.dumps(d,sort_keys=True)),
           'copy':{k:source.get(k) for k in ('sha256','licence','bytes')},'status':status.get('status')}
    return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()

def local_stamp(path):
    try:
        p=Path(path)
        if not p.is_file():return None
        stat=p.stat()
        return {'bytes':stat.st_size,'mtime_ns':stat.st_mtime_ns}
    except (OSError,TypeError):return None

def unchanged(entry,signature):
    return (entry.get('status') in SETTLED and entry.get('selection_fingerprint')==signature
            and entry.get('local_stamp') is not None and entry['local_stamp']==local_stamp(entry.get('path')))

def import_revision(store):
    objects=[item for item in store.entries('screening/') if item['key'].endswith('.json')]
    if not objects or any(not item.get('etag') for item in objects):return None
    return hashlib.sha256(json.dumps(sorted((item['key'],item['etag']) for item in objects)).encode()).hexdigest()

def working_sources(record,papers):
    """Identify a main working source by screening ID or explicit registered citation."""
    from paper_paths import resolve_paper
    found=[]
    name=record.get('pdf_file')
    if name and Path(name).name==name:found.append(resolve_paper(papers,name))
    key=str(record.get('key') or '').lstrip('@')
    if re.fullmatch(r'[A-Za-z0-9_-]+',key):found.append(resolve_paper(papers,key+'.pdf'))
    found.extend(sorted(papers.glob(record['id']+'_*.pdf')))
    found.append(papers/(record['id']+'.pdf'))
    return list(dict.fromkeys(p for p in found if p.suffix.lower()=='.pdf' and not p.stem.endswith('_annotated')
                             and p.is_file() and p.stat().st_size>0))

def receipts(store,id):
    return [store.decision(item) for item in store.entries(f'{oa.PREFIX}decisions/{id}/')]

def kept(record,decisions):
    if record.get('duplicate_of'):return False
    selected=[]
    for stage in STAGES:
        remote=[d for d in decisions if d.get('stage')==stage]
        if remote:selected.extend(d.get('decision') for d in remote)
        else:
            local=[d for d in record.get('screening',[]) if d.get('stage')==stage and not d.get('role')]
            if local:selected.append(local[-1].get('decision'))
    return 'include' in selected and 'exclude' not in selected

def filename(record):
    label=str(record.get('key') or '').lstrip('@')
    if not label:
        authors=record.get('authors') or []
        first=record.get('first_author') or (authors[0] if isinstance(authors,list) and authors else str(authors).split(';')[0])
        first=str(first or 'Paper').split(',')[0]
        label=first+str(record.get('year') or '')
    label=unicodedata.normalize('NFKD',label).encode('ascii','ignore').decode()
    label=re.sub(r'[^A-Za-z0-9_-]','',label)[:100] or 'Paper'
    if not oa.ID.fullmatch(str(record.get('id',''))):raise ValueError('Invalid record ID')
    return record['id']+'_'+label+'.pdf'

def checksum(path):
    with path.open('rb') as handle:return hashlib.file_digest(handle,'sha256').hexdigest()

def matches(path,source):
    return path.is_file() and (not source.get('bytes') or path.stat().st_size==source['bytes']) and checksum(path)==source.get('sha256')

def write_json(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile('w',dir=path.parent,prefix='.sync-',delete=False) as handle:
        json.dump(value,handle,ensure_ascii=False,indent=2);handle.write('\n');name=handle.name
    try:os.replace(name,path)
    finally:Path(name).unlink(missing_ok=True)

def sync_record(store,record,status,folder,papers,old=None,execute=False,decisions=None):
    id=record['id'];source=status.get('source') or {}
    result={'id':id,'title':record.get('title'),'doi':record.get('doi'),'citation_key':record.get('key'),
            'checked_at':oa.now(),'eligible':False,'source':source}
    if not kept(record,receipts(store,id) if decisions is None else decisions):return dict(result,status='not_kept')
    result['eligible']=True
    if status.get('status')!='available' or not oa.licence(source.get('licence')) or not re.fullmatch(r'[a-f0-9]{64}',str(source.get('sha256',''))):
        return dict(result,status='no_collected_copy')
    # A prepared/OCR source can differ from the OA edition. Identity, not byte
    # equality, establishes that this paper already has a working source.
    existing=working_sources(record,papers)
    originals=list((papers/'_originals').glob(id+'_*.pdf'))
    for path in existing+originals:
        if matches(path,source):return dict(result,status='already_in_papers',path=str(path))
    if existing:
        return dict(result,status='working_source_present',path=str(existing[0]),
                    local_source_sha256=checksum(existing[0]),
                    note='Working source differs from collected OA copy; preserved without another download')
    target=folder/filename(record)
    if old and old.get('path'):
        previous=Path(old['path'])
        if previous.parent.resolve()==folder.resolve() and previous.name.startswith(id+'_') and previous.suffix=='.pdf' and previous.exists():target=previous
    if target.exists():
        return dict(result,status='already_synced' if matches(target,source) else 'local_copy_changed',path=str(target))
    result['path']=str(target)
    if not execute:return dict(result,status='would_download')
    content=store.call('GET',f'{oa.PREFIX}pdf/{id}.pdf')
    if content is None:return dict(result,status='copy_unavailable')
    if hashlib.sha256(content).hexdigest()!=source['sha256']:raise ValueError(f'{id}: PDF checksum differs from the collection receipt')
    oa.verify_pdf(content)
    if not kept(record,receipts(store,id)):return dict(result,status='not_kept',eligible=False)
    folder.mkdir(parents=True,exist_ok=True)
    # Exclusive creation preserves an unexpected existing file or another writer.
    created=False
    try:
        with target.open('xb') as handle:
            created=True;handle.write(content);handle.flush();os.fsync(handle.fileno())
        if not kept(record,receipts(store,id)):
            target.unlink();return dict(result,status='not_kept',eligible=False)
        result['status']='downloaded'
        write_json(target.with_suffix('.source.json'),result)
    except BaseException:
        if created:target.unlink(missing_ok=True)
        raise
    return result

def sync_chapter(chapter,destination,papers,execute=False,limit=None,recheck=False):
    print(f'{chapter.title()}: checking collected copies and saved screening decisions…',flush=True)
    store=oa.R2(oa.BUCKETS[chapter]);index=store.get(oa.PREFIX+'index.json',{})
    available={id:s for id,s in index.items() if oa.ID.fullmatch(id) and s.get('status')=='available'}
    grouped={}
    for item in store.entries(oa.PREFIX+'decisions/'):
        d=store.decision(item);id=d.get('id') or item['key'].split('/')[2];grouped.setdefault(id,[]).append(d)
    folder=destination/chapter;ledger_path=folder/'.open-access-sync.json'
    ledger=json.loads(ledger_path.read_text()) if ledger_path.exists() else {'version':1,'chapter':chapter,'records':{}}
    if ledger.get('version')!=1 or ledger.get('chapter')!=chapter:raise ValueError('Unrecognised local sync manifest; preserved without changes')
    if chapter!='aphasia':
        available={id:s for id,s in available.items() if kept({'id':id},grouped.get(id,[]))}
        if available and not store.get(oa.PREFIX+'decisions-ready.json'):
            raise RuntimeError(f'{chapter.title()} decision reconciliation must finish before syncing PDFs')
        revision=import_revision(store) if available else None
        cached={id:e['candidate'] for id,e in ledger['records'].items() if e.get('candidate')}
        # Object hashes detect edited imports without downloading every chunk.
        rows=([cached[id] for id in available] if not recheck and revision and revision==ledger.get('import_revision') and available.keys()<=cached.keys()
              else oa.candidates(chapter,store) if available else [])
        if available:ledger['import_revision']=revision
    else:
        rows=oa.candidates(chapter,store) if available else []
    if chapter!='aphasia' and available:
        current={r['id']:r for r in rows}
        for id,entry in ledger['records'].items():
            if id in current:entry['candidate']=current[id]
            else:entry.pop('candidate',None)
    selected=[r for r in rows if r['id'] in available and kept(r,grouped.get(r['id'],[]))]
    eligible_ids={r['id'] for r in selected}
    for id,entry in ledger['records'].items():
        entry['eligible']=id in eligible_ids
        entry['selection_checked_at']=oa.now()
    signatures={r['id']:fingerprint(r,available[r['id']],grouped.get(r['id'],[])) for r in selected}
    todo=[];skipped=0
    for record in selected:
        id=record['id'];old=ledger['records'].get(id,{})
        if not recheck and unchanged(old,signatures[id]):skipped+=1;continue
        # Migrate old receipts and recognise prepared papers locally. This is a
        # one-time baseline, never a reason to download another edition.
        if not recheck and working_sources(record,papers):
            local=sync_record(store,record,available[id],folder,papers,old,False,grouped.get(id,[]))
            if local['status'] in SETTLED:
                local.update(selection_fingerprint=signatures[id],local_stamp=local_stamp(local.get('path')),candidate=record)
                ledger['records'][id]=local;skipped+=1;continue
        if not recheck and old.get('status') in SETTLED and not old.get('selection_fingerprint') and old.get('path'):
            path=Path(old['path'])
            if path.is_file() and matches(path,available[id].get('source') or {}):
                old.update(selection_fingerprint=signatures[id],local_stamp=local_stamp(path),candidate=record)
                skipped+=1;continue
        todo.append(record)
    if limit is not None:todo=todo[:limit]
    print(f'{chapter.title()}: {len(selected)} kept with a collected PDF; {skipped} already handled; {len(todo)} new, changed or pending.',flush=True)
    counts={};failures=0
    for n,record in enumerate(todo,1):
        id=record['id']
        try:
            result=sync_record(store,record,available[id],folder,papers,ledger['records'].get(id),execute)
            result.update(selection_fingerprint=signatures[id],local_stamp=local_stamp(result.get('path')),candidate=record)
            ledger['records'][id]=result
            if execute:write_json(ledger_path,ledger)
            outcome=result['status'];counts[outcome]=counts.get(outcome,0)+1
            print(f'[{chapter} {n}/{len(todo)}] {filename(record)} — {outcome}',flush=True)
        except Exception as exc:
            failures+=1;print(f'[{chapter} {n}/{len(todo)}] {id} — {type(exc).__name__}: {exc}',flush=True)
    if execute and (selected or ledger_path.exists()):write_json(ledger_path,ledger)
    print(json.dumps({'chapter':chapter,'kept_with_collected_pdf':len(selected),'already_handled':skipped,'processed':len(todo),'counts':counts,'errors':failures}),flush=True)
    return failures

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo',type=Path,default=oa.ROOT)
    p.add_argument('--destination',type=Path)
    p.add_argument('--chapter',choices=[*oa.BUCKETS,'all'],default='all')
    p.add_argument('--wrangler');p.add_argument('--account-id');p.add_argument('--limit',type=int)
    p.add_argument('--recheck',action='store_true',help='Recheck all eligible records and refresh imports; still preserves existing working PDFs')
    p.add_argument('--execute',action='store_true');p.add_argument('--dry-run',dest='execute',action='store_false')
    args=p.parse_args();oa.ROOT=args.repo.resolve();papers=(oa.ROOT/'papers').resolve()
    destination=(args.destination or papers/'_incoming/open-access').resolve()
    if args.wrangler:os.environ['STROKE_KB_WRANGLER']=args.wrangler
    if args.account_id:os.environ['CLOUDFLARE_ACCOUNT_ID']=args.account_id
    if args.limit is not None and args.limit<0:p.error('Limit must not be negative')
    lock=Path(tempfile.gettempdir())/('stroke-kb-local-sync-'+hashlib.sha256(str(destination).encode()).hexdigest()[:20]+'.lock')
    with lock.open('a') as handle:
        try:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise SystemExit('A local PDF sync is already running for this folder.')
        failed=0
        for chapter in (list(oa.BUCKETS) if args.chapter=='all' else [args.chapter]):
            try:failed+=sync_chapter(chapter,destination,papers,args.execute,args.limit,args.recheck)
            except Exception as exc:failed+=1;print(f'{chapter}: {type(exc).__name__}: {exc}',flush=True)
    print(f'Incoming folder: {destination}\nNo working PDFs changed; no formatting or models started.',flush=True)
    if failed:raise SystemExit(1)

if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:print('\nStopped. Run the same command to resume.',flush=True);raise SystemExit(130)
