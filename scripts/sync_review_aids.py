"""Upload completed local Dysphagia review aids privately; never approve findings."""
import contextlib
import argparse, datetime, gzip, hashlib, html, json, mimetypes, os, re, subprocess
from pathlib import Path
from urllib.parse import unquote, urlsplit
from collect_open_access import R2
from review_publish_lock import publication_lock
from build_review_packet import packet
from annotate_review_packet import annotated_packet

def check_existing_packets(store,objects):
    # Reusing a batch name must never silently replace evidence that someone reviewed.
    for key,(data,_,_) in objects.items():
        if not key.endswith('/reviewer.json'):continue
        previous=store.call('GET',key+'.gz')
        if previous is None:continue
        old=json.loads(gzip.decompress(previous));new=json.loads(data)
        if any(old.get(field)!=new.get(field) for field in ('findings','bindings')) or old['paper']['sha256']!=new['paper']['sha256']:
            raise ValueError('Existing review evidence differs; publish a new versioned batch instead of overwriting '+key)

def prepare(batch):
    if not re.fullmatch(r'[a-zA-Z0-9_-]+',batch.name): raise ValueError('Invalid batch name')
    manifest=json.loads((batch/'manifest.json').read_text())
    if manifest.get('chapter')!='dysphagia': raise ValueError('Expected a Dysphagia batch')
    status=json.loads((batch/'review/batch-status.json').read_text())
    papers={p['key']:p for p in manifest['papers']}
    objects={}; entries=[]
    for item in status['papers']:
        key=item['paper']; paper=papers[key]; directory=batch/'review'/key
        if item['status'] not in ('requires_revision','completed','complete','ready_for_review','requires_source_review','requires_visual_review'): continue
        report=(directory/'review.html').read_text()
        audit=json.loads((directory/'audit.json').read_text())
        if not re.fullmatch(r'DYS_[a-f0-9]{16}',key): raise ValueError('Invalid paper key')
        if hashlib.sha256(Path(paper['pdf']).read_bytes()).hexdigest()!=paper['pdf_sha256']: raise ValueError('Source PDF changed: '+key)
        prefix=f'review-aids/{batch.name}/{key}/'
        # Resolve only actual files referenced by this report; sources stay private.
        def replace(match):
            original=html.unescape(match.group(2)); url=urlsplit(original)
            if url.scheme!='file': return match.group(0)
            path=Path(unquote(url.path)).resolve()
            allowed=path==Path(paper['pdf']).resolve() or path.is_relative_to(batch.resolve())
            if not allowed or not path.is_file(): raise ValueError(f'Unavailable review dependency: {path}')
            data=path.read_bytes(); name='assets/'+hashlib.sha256(data).hexdigest()+path.suffix.lower()
            objects[prefix+name]=(data,mimetypes.guess_type(path.name)[0] or 'application/octet-stream',False)
            return match.group(1)+html.escape(name+('#'+url.fragment if url.fragment else ''),quote=True)+match.group(3)
        report=re.sub(r'((?:src|href)=["\x27])([^"\x27]+)(["\x27])',replace,report)
        banner='<nav><a href="/#/drafts">Back to draft review</a> · <a href="https://aphasia-kb.app/">Aphasia KB</a> · <a href="https://webapps.neurodesk.org/calmar/">CALMaR</a><p>Saved review aid — unapproved. Unresolved source checks must be reviewed against the original Results, tables and figures. Opening this page does not approve or publish findings.</p><a href="audit.json">Open source-check audit</a></nav>'
        if re.search(r'<body[^>]*>',report):
            report=re.sub(r'(<body[^>]*>)',lambda m:m.group(1)+banner,report,count=1)
        else:
            report=report.replace('<h1',banner+'<h1',1)
        objects[prefix+'review.html']=(report.encode(),'text/html; charset=utf-8',True)
        for name in ('audit.json','evidence.json','study-frame.json','proposals.json','status.json','worklist.json','measurement-audit.json','measurement-sources.json'):
            p=directory/name
            if p.exists(): objects[prefix+name]=(p.read_bytes(),'application/json',True)
        reviewer=packet(paper,directory,prefix)
        annotated,annotation=annotated_packet(reviewer,paper['pdf'],batch/'annotations'/key)
        if annotated:
            data=annotated.read_bytes();name='assets/'+hashlib.sha256(data).hexdigest()+'.pdf'
            objects[prefix+name]=(data,'application/pdf',False)
            reviewer['paper'].update({'original_pdf':reviewer['paper']['pdf'],'pdf':'/'+prefix+name,'annotated_pdf':'/'+prefix+name,
                'annotation_passages_placed':len(annotation['placed']),'annotation_passages_missed':len(annotation['missed'])})
        objects[prefix+'annotation-audit.json']=(json.dumps(annotation).encode(),'application/json',True)
        objects[prefix+'reviewer.json']=(json.dumps(reviewer,ensure_ascii=False).encode(),'application/json',True)
        entries.append({'packet':'/'+prefix+'reviewer.json','id':paper['record_id'],'title':paper.get('title') or key,'batch':batch.name,'status':'requires_source_review','approved':False,'review':'/'+prefix+'review.html','audit':'/'+prefix+'audit.json','source_sha256':paper['pdf_sha256']})
    if not entries: raise ValueError('No completed review aids found')
    return objects,entries

def register_packets(root,objects):
    """The website builds from GitHub packets, not just the private asset index."""
    from chapter_review import write_json
    count=0
    for key,(data,_,_) in objects.items():
        if not key.endswith('/reviewer.json'):continue
        value=json.loads(data)
        paper_id=value.get('paper',{}).get('id','')
        if value.get('chapter')!='dysphagia' or not re.fullmatch(r'DYS-[a-f0-9]{16}',paper_id):raise ValueError('Invalid registered chapter packet')
        paper_key=paper_id.replace('-','_',1)
        if any(not path.startswith('dysphagia/'+paper_key+'/') for path in value.get('bindings',{})):raise ValueError('Packet binding belongs to another paper')
        target=root/'chapters/dysphagia/packets'/f'{paper_key}.json'
        if target.exists() and json.loads(target.read_text())['paper']['sha256']!=value['paper']['sha256']:raise ValueError('Source PDF differs from the registered paper')
        write_json(target,value);count+=1
    return count

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('batch',type=Path);ap.add_argument('--upload',action='store_true');ap.add_argument('--wrangler');args=ap.parse_args()
    root=Path(__file__).resolve().parents[1]
    os.environ.setdefault('CLOUDFLARE_ACCOUNT_ID',json.loads((root/'deployment/open-access.json').read_text())['account_id'])
    common=subprocess.run(['git','-C',str(root),'rev-parse','--path-format=absolute','--git-common-dir'],capture_output=True,text=True,check=True).stdout.strip()
    installed=next((p for p in [root/'portal/node_modules/.bin/wrangler',Path(common).parent/'portal/node_modules/.bin/wrangler'] if p.exists()),None)
    wrangler=args.wrangler or os.environ.get('STROKE_KB_WRANGLER') or str(installed or '')
    if wrangler and Path(wrangler).is_file(): os.environ['STROKE_KB_WRANGLER']=wrangler
    objects,entries=prepare(args.batch.resolve()); raw=stored=0
    r2=R2('dysphagia-kb-private') if args.upload else None
    with publication_lock(r2) if r2 else contextlib.nullcontext():
        if r2:check_existing_packets(r2,objects)
        for key,(data,kind,compress) in objects.items():
            payload=gzip.compress(data,mtime=0) if compress else data; raw+=len(data);stored+=len(payload)
            if r2:
                remote=key+('.gz' if compress else '')
                r2.call('PUT',remote,payload,content_type='application/gzip' if compress else kind)
                check=r2.call('GET',remote)
                if check!=payload:raise RuntimeError('Upload verification failed: '+key)
        if r2:
            index=r2.get('review-aids/index.json',{'papers':[]})
            merged={p['id']:p for p in index['papers']};merged.update({p['id']:p for p in entries})
            r2.put('review-aids/index.json',{'updated_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'papers':list(merged.values()),'approved':False})
    registered=register_packets(root,objects) if r2 else 0
    print(json.dumps({'registered_packets':registered,'deployment':'Commit and merge registered packet changes to update the online queue' if registered else 'No registered packets changed','uploaded':args.upload,'papers':len(entries),'objects':len(objects),'original_bytes':raw,'stored_bytes':stored}))
if __name__=='__main__': main()
