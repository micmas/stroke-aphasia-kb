"""Publish annotated copies without regenerating findings or invalidating saved reviews."""
import argparse,copy,datetime,gzip,hashlib,json,os
from pathlib import Path
from annotate_review_packet import annotated_packet
from collect_open_access import R2
from review_publish_lock import publication_lock

def attach_annotations(packet,url,summary):
    result=copy.deepcopy(packet)
    original=packet['paper'].get('original_pdf',packet['paper']['pdf'])
    if url is None:
        if packet['paper'].get('annotated_pdf') and not packet['paper'].get('original_pdf'):
            raise ValueError('Original PDF is required to remove obsolete annotations')
        result['paper']['pdf']=original
        for field in ('annotated_pdf','annotation_passages_placed','annotation_passages_missed'):
            result['paper'].pop(field,None)
    else:result['paper'].update({'original_pdf':original,
        'pdf':url,'annotated_pdf':url,'annotation_passages_placed':len(summary['placed']),
        'annotation_passages_missed':len(summary['missed'])})
    if result['bindings']!=packet['bindings'] or result['findings']!=packet['findings'] or result['paper'].get('sha256')!=packet['paper'].get('sha256'):
        raise ValueError('Annotation update changed source or review identity')
    return result

def sync(batch):
    root=Path(__file__).resolve().parents[1]
    os.environ.setdefault('CLOUDFLARE_ACCOUNT_ID',json.loads((root/'deployment/open-access.json').read_text())['account_id'])
    bucket=R2('dysphagia-kb-private')
    with publication_lock(bucket):
        sync_locked(batch,bucket)

def sync_locked(batch,bucket):
    index=bucket.get('review-aids/index.json',None)
    if not index:raise ValueError('No live review index')
    papers={p['record_id']:p for p in json.loads((batch/'manifest.json').read_text())['papers']}
    for entry in index['papers']:
        if entry['id'] not in papers:continue
        paper=papers[entry['id']];key=entry['packet'].lstrip('/')+'.gz'
        before=bucket.call('GET',key);packet=json.loads(gzip.decompress(before))
        if packet['paper']['sha256']!=paper['pdf_sha256']:raise ValueError('Live packet refers to another source version')
        pdf,summary=annotated_packet(packet,paper['pdf'],batch/'annotations'/paper['key'])
        url=None
        if pdf:
            data=pdf.read_bytes();asset=entry['packet'].lstrip('/').rsplit('/',1)[0]+'/assets/'+hashlib.sha256(data).hexdigest()+'.pdf'
            bucket.call('PUT',asset,data,content_type='application/pdf')
            if bucket.call('GET',asset)!=data:raise RuntimeError('Annotation upload verification failed')
            url='/'+asset
        after=attach_annotations(packet,url,summary)
        if bucket.call('GET',key)!=before:raise RuntimeError('Review packet changed concurrently; retry without overwriting it')
        payload=gzip.compress(json.dumps(after,ensure_ascii=False).encode(),mtime=0)
        bucket.call('PUT',key,payload,content_type='application/gzip')
        if bucket.call('GET',key)!=payload:raise RuntimeError('Packet upload verification failed')
        print(paper['key'],len(summary['placed']),'located;',len(summary['missed']),'unlocated; existing findings and review bindings preserved',flush=True)
    # Annotation-only changes do not rewrite the shared paper index.

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('batch',type=Path);a=parser.parse_args();sync(a.batch)
