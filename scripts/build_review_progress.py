"""Build a private review-progress baseline; never export reviewer data publicly."""
import argparse,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def load_export(path):
    data=json.loads(path.read_text())
    return json.loads(''.join((path.parent/p).read_text() for p in data['parts'])) if data.get('_kb_json_parts') else data
def approval_totals(findings):
    """Count canonical approved findings, never requests, held records or model checks."""
    approved=[f for f in findings if f.get('source_status')=='approved']
    counts={'human':0,'automatic':0,'unreported':0}
    for f in approved:
        kind=f.get('review_kind')
        if kind not in ('human','model'):
            reviewer=str((f.get('review') or {}).get('reviewer') or f.get('reviewer') or '')
            kind='model' if reviewer.startswith('model:') else 'human' if reviewer.startswith('human:') else None
        counts['automatic' if kind=='model' else 'human' if kind=='human' else 'unreported']+=1
    return {'approved_findings':len(approved),
            'approved_papers':len({f['citation'] for f in approved if f.get('citation')}),
            'approved_by_kind':counts}

def build(portal,root=ROOT):
    kb=load_export(portal/'export/stroke-aphasia-kb-drafts.json')
    binding_data=json.loads((portal/'drafts.json').read_text())
    bindings=binding_data['drafts']
    manifest=json.loads((portal/'manifest.json').read_text())
    if not isinstance(bindings,dict) or (not bindings and not binding_data.get('exportDigest')):
        raise ValueError('Current source bindings required; an unbound export is not an empty queue')
    drafts=[{'id':path,'digest':b['digest'],'findings':b['findings']} for path,b in bindings.items()]
    records=[];settled=[]
    for folder in ['inbox','applied']:
        for path in (root/'logs/portal'/folder).glob('*.json'):
            r=json.loads(path.read_text())
            if folder=='applied': settled.append('\n'.join(str(r.get(k) or '') for k in ['kind','id','reviewer','submitted']))
            elif r.get('kind') in ['verdict','resolve','edit','mark','screen']:
                records.append({k:r.get(k) for k in ['kind','id','reviewer','submitted','draft_digest','verdict','stage','decision','per_finding']})
    for path,b in bindings.items():
        for r in b.get('reviews',[]):
            if not str(r.get('by','')).startswith('human:'):continue
            if r.get('stale') or r.get('reviewed_digest')!=b['digest']:continue
            records.append({'id':path,'kind':'verdict','draft_digest':b['digest'],'reviewer':str(r.get('by','')).removeprefix('human:'),'submitted':r.get('date',''),'verdict':'agree_defer','per_finding':r.get('findings',[])})
    draft_papers={f.get('citation') for f in kb['findings'] if f.get('source_path') in bindings and f.get('citation')}
    result={'draft_papers':len(draft_papers) if draft_papers or not bindings else None,'chapter':'aphasia','updated_at':manifest['built'],'drafts':drafts,'records':records,'settled':settled,'approvers':manifest.get('approvers',[]),**approval_totals(kb['findings'])}
    # Outside the static site: this contains private reviewer identifiers.
    out=portal.parent/'review-progress.json';out.write_text(json.dumps(result,ensure_ascii=False));return out
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--portal-dir',type=Path,default=ROOT/'portal/dist');args=parser.parse_args();print(build(args.portal_dir))
