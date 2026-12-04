"""Rewrite saved Dysphagia proposals with their existing reviewer; never re-extract.

Use a fresh output batch. Source proposals and the dual extractions are read-only.
The result is still a review aid, not an approval or a publication.
"""
import argparse,copy,hashlib,json,shutil
from pathlib import Path
from dysphagia_draft_writer import write_statement
from dysphagia_quality import issues,BLOCKING_CODES
from relationship_review import render_sheet

def read(p):return json.loads(p.read_text())
def save(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def rewrite(batch,out,papers=None):
    manifest=read(batch/'manifest.json')
    if manifest.get('chapter')!='dysphagia':raise ValueError('Expected a Dysphagia source batch')
    if out.exists():raise ValueError('Use a fresh output batch; saved drafts are preserved')
    out.mkdir(parents=True);save(out/'manifest.json',manifest)
    statuses=[]
    for paper in manifest['papers']:
        key=paper['key']
        if papers and key not in papers:continue
        original=batch/'review'/key;dest=out/'review'/key
        if not (original/'proposals.json').exists():continue
        status=read(original/'status.json');model=status['binding']['model'];host=status['binding'].get('host','http://localhost:11434')
        if sha(Path(paper['pdf']))!=paper['pdf_sha256']:raise ValueError('Original PDF changed')
        names=['proposals.json','evidence.json','study-frame.json','audit.json','worklist.json','measurement-audit.json','measurement-sources.json']
        input_hashes={name:sha(original/name) for name in names if (original/name).exists()}
        dest.mkdir(parents=True)
        evidence=read(original/'evidence.json');proposals=read(original/'proposals.json');frame=read(original/'study-frame.json');audit=read(original/'audit.json')
        sources={p['evidence_id']:p for p in evidence['passages']};tables={t['table_id']:t for t in evidence['tables']}
        rewritten=[];held=[];failures=[]
        for unit in proposals['units']:
            # Cited studies and contextual endpoints remain auditable, not new findings.
            hard=[x for x in issues(unit,sources) if x['id'] in {'secondary_result','result_attribution','study_characteristics','methodological_endpoint','candidate_structure'}]
            if hard:
                held.append(dict(unit=unit,reason=hard));continue
            print(key,unit['id'],'draft wording with existing reviewer',model,flush=True)
            try:
                value=write_statement(unit,sources,frame,tables,paper['pdf'],dest/'clinical-statements'/unit['id'],model,host)
            except Exception as exc:
                value=copy.deepcopy(unit);value['statement_scope_status']='unresolved';value['statement_source_concerns']=['Draft wording failed validation; original proposal retained: '+str(exc)[:500]]
                failures.append(dict(id=unit['id'],error=str(exc)[:1000]))
            rewritten.append(value)
        updated=copy.deepcopy(proposals);updated['units']=rewritten;updated.setdefault('suppressed_units',[]).extend(held)
        audit['draft_writing']={'approved':False,'source_batch':str(batch),'input_hashes':input_hashes,'model':model,'source_units':len(proposals['units']),'rewritten':len(rewritten)-len(failures),'failed_rewrites':failures,'held_context_or_cited':len(held),'policy':'Original extractions and selected analysis identities were preserved. Rewritten statements require source verification, scope checks and complete Results/table/figure coverage.'}
        # Copy only image dependencies used by the report, preserving hash identities.
        for table in evidence['tables']:
            for image in table.get('source_images',[]):
                source=Path(image['path']);target=dest/'source-images'/(image['sha256']+'.png')
                if sha(source)!=image['sha256']:raise ValueError('Saved table image changed')
                target.parent.mkdir(exist_ok=True);shutil.copy2(source,target);image['path']=str(target)
        for name in names:
            if name not in ['proposals.json','evidence.json','study-frame.json','audit.json'] and (original/name).exists():shutil.copy2(original/name,dest/name)
        save(dest/'proposals.json',updated);save(dest/'evidence.json',evidence);save(dest/'study-frame.json',frame);save(dest/'audit.json',audit)
        render_sheet(dest,evidence,frame,rewritten,audit,Path(paper['pdf']))
        if input_hashes!={name:sha(original/name) for name in input_hashes}:raise ValueError('Original review inputs changed during rewrite')
        save(dest/'status.json',dict(status='requires_source_review',approved=False,binding=dict(source_batch=str(batch),input_hashes=input_hashes,model=model,model_digest=status['binding'].get('model_digest'),pdf_sha256=paper['pdf_sha256'])))
        statuses.append(dict(paper=key,status='requires_source_review'))
        save(out/'review/batch-status.json',dict(approved=False,papers=statuses,note='Draft wording changed, not extraction or approval. Source verification is required.'))
    return statuses

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('batch',type=Path);p.add_argument('--output',type=Path,required=True);p.add_argument('--papers',nargs='+');a=p.parse_args()
    rewrite(a.batch.resolve(),a.output.resolve(),a.papers)
