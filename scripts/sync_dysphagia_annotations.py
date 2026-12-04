"""Publish annotated copies without regenerating findings or invalidating saved reviews."""
import argparse,copy,datetime,gzip,hashlib,json,os
from pathlib import Path
from annotate_review_packet import annotated_packet
from collect_open_access import R2

def attach_annotations(packet,url,summary):
    result=copy.deepcopy(packet)
    result['paper'].update({'original_pdf':packet['paper'].get('original_pdf',packet['paper']['pdf']),
        'pdf':url,'annotated_pdf':url,'annotation_passages_placed':len(summary['placed']),
        'annotation_passages_missed':len(summary['missed'])})
    assert result['bindings']==packet['bindings'] and result['findings']==packet['findings']
    return result

def sync(batch):
    root=Path(__file__).resolve().parents[1]
    os.environ.setdefault('CLOUDFLARE_ACCOUNT_ID',json.loads((root/'deployment/open-access.json').read_text())['account_id'])
    bucket=R2('dysphagia-kb-private');index=bucket.get('review-aids/index.json',None)
    if not index:raise ValueError('No live review index')
    papers={p['record_id']:p for p in json.loads((batch/'manifest.json').read_text())['papers']}
    for entry in index['papers']:
        if entry['id'] not in papers:continue
        paper=papers[entry['id']];key=entry['packet'].lstrip('/')+'.gz'
        before=bucket.call('GET',key);packet=json.loads(gzip.decompress(before))
        if packet['paper']['sha256']!=paper['pdf_sha256']:raise ValueError('Live packet refers to another source version')
        pdf,summary=annotated_packet(packet,paper['pdf'],batch/'annotations'/paper['key'])
        if not pdf:continue
        data=pdf.read_bytes();asset=entry['packet'].lstrip('/').rsplit('/',1)[0]+'/assets/'+hashlib.sha256(data).hexdigest()+'.pdf'
        bucket.call('PUT',asset,data,content_type='application/pdf')
        if bucket.call('GET',asset)!=data:raise RuntimeError('Annotation upload verification failed')
        after=attach_annotations(packet,'/'+asset,summary)
        if bucket.call('GET',key)!=before:raise RuntimeError('Review packet changed concurrently; retry without overwriting it')
        payload=gzip.compress(json.dumps(after,ensure_ascii=False).encode(),mtime=0)
        bucket.call('PUT',key,payload,content_type='application/gzip')
        if bucket.call('GET',key)!=payload:raise RuntimeError('Packet upload verification failed')
        print(paper['key'],len(summary['placed']),'located;',len(summary['missed']),'unlocated; existing findings and review bindings preserved',flush=True)
    # Re-read index to retain concurrent changes to other papers.
    current=bucket.get('review-aids/index.json',None);current['updated_at']=datetime.datetime.now(datetime.timezone.utc).isoformat();bucket.put('review-aids/index.json',current)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('batch',type=Path);a=parser.parse_args();sync(a.batch)
