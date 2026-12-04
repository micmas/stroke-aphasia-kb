"""Build a separate, cached annotated PDF from a review packet; never change its source."""
import hashlib,json
from pathlib import Path
import yaml
from annotate_paper import annotate

def annotated_packet(packet, source, cache):
    source=Path(source);cache=Path(cache);cache.mkdir(parents=True,exist_ok=True)
    source_hash=hashlib.sha256(source.read_bytes()).hexdigest()
    if source_hash!=packet['paper']['sha256']:raise ValueError('Source PDF changed')
    findings=[{'id':f['id'],'source_passages':f.get('source_passages',[])} for f in packet['findings']]
    if not any(f['source_passages'] for f in findings):return None,{'placed':[],'missed':[]}
    signature=hashlib.sha256(json.dumps({'source':source_hash,'findings':findings,'annotator':hashlib.sha256(Path(__file__).with_name('annotate_paper.py').read_bytes()).hexdigest()},sort_keys=True).encode()).hexdigest()
    output=cache/(signature+'.pdf');report=cache/(signature+'.json')
    if output.exists() and report.exists():return output,json.loads(report.read_text())
    draft=cache/(signature+'.md');draft.write_text('---\n'+yaml.safe_dump({'findings':findings},allow_unicode=True)+'---\n')
    summary=annotate(draft,source,output,add_legend=False)
    report.write_text(json.dumps(summary,indent=2));draft.unlink()
    if hashlib.sha256(source.read_bytes()).hexdigest()!=source_hash:raise ValueError('Source PDF changed during annotation')
    return output,summary
