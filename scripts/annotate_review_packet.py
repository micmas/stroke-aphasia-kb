"""Build a separate, validated annotated PDF; never change its source."""
import hashlib,json,tempfile
from pathlib import Path
import pymupdf
import yaml
from annotate_paper import annotate

def validate_copy(source_bytes, output):
    with pymupdf.open(stream=source_bytes,filetype='pdf') as source, pymupdf.open(output) as marked:
        if len(source)!=len(marked) or [p.get_text() for p in source]!=[p.get_text() for p in marked]:
            raise ValueError('Annotation changed the source page count or text')

def annotated_packet(packet, source, cache):
    source=Path(source);cache=Path(cache);cache.mkdir(parents=True,exist_ok=True)
    source_bytes=source.read_bytes();source_hash=hashlib.sha256(source_bytes).hexdigest()
    if source_hash!=packet['paper']['sha256']:raise ValueError('Source PDF changed')
    findings=[{'id':f['id'],'source_passages':f.get('source_passages',[])} for f in packet['findings']]
    if not any(f['source_passages'] for f in findings):return None,{'placed':[],'missed':[]}
    signature=hashlib.sha256(json.dumps({'source':source_hash,'findings':findings,'cache_version':2,'pymupdf':pymupdf.VersionBind,'add_legend':False,'annotator':hashlib.sha256(Path(__file__).with_name('annotate_paper.py').read_bytes()).hexdigest()},sort_keys=True).encode()).hexdigest()
    output=cache/(signature+'.pdf');report=cache/(signature+'.json')
    if output.exists() and report.exists():
        summary=json.loads(report.read_text())
        if summary.get('annotated_sha256')==hashlib.sha256(output.read_bytes()).hexdigest():
            validate_copy(source_bytes,output)
            return output,summary
    # Unique staging files avoid sharing a partially written cache entry across runs.
    with tempfile.TemporaryDirectory(dir=cache) as temporary:
        staging=Path(temporary);snapshot=staging/'source.pdf';snapshot.write_bytes(source_bytes)
        draft=staging/'draft.md';draft.write_text('---\n'+yaml.safe_dump({'findings':findings},allow_unicode=True)+'---\n')
        marked=staging/'annotated.pdf';summary=annotate(draft,snapshot,marked,add_legend=False)
        validate_copy(source_bytes,marked)
        if hashlib.sha256(source.read_bytes()).hexdigest()!=source_hash:raise ValueError('Source PDF changed during annotation')
        summary['annotated_sha256']=hashlib.sha256(marked.read_bytes()).hexdigest()
        staged_report=staging/'report.json';staged_report.write_text(json.dumps(summary,indent=2))
        marked.replace(output);staged_report.replace(report)
    return output,summary
