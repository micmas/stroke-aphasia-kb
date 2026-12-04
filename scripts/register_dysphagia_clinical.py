"""Build source-bound review packets from a completed whole-paper clinical pass.

Registration changes drafts only. Upload PDF copies privately before committing the
registered packets; the shared deployment then exposes the exact GitHub versions.
"""
import argparse, copy, datetime as dt, hashlib, json, os
from pathlib import Path
from annotate_review_packet import annotated_packet
from chapter_review import write_json
from collect_open_access import R2
ROOT=Path(__file__).resolve().parents[1]

def packet(result,previous,audit):
    findings=[];bindings={};paper=copy.deepcopy(previous['paper']);seen=set()
    key=result['paper']['key']
    for row in result['findings']:
        identity=row['analysis_key'].strip().lower()
        uid='F'+hashlib.sha256((key+'\n'+identity).encode()).hexdigest()[:16]
        if uid in seen:raise ValueError('Duplicate analysis identity must be reconciled before registration: '+identity)
        seen.add(uid);path=f'dysphagia/{key}/{uid}'
        origin='prior_study' if row['evidence_type']=='cited_study' else 'current_study'
        holds=[]
        if origin=='prior_study':holds.append(dict(id='secondary_result',note='Extract the original cited study before treating it as primary evidence.'))
        f=dict(id=uid,source_path=path,source_status='in_review',source_kind='proposal',clinical_source_kind=row['exposure_kind'],
            source_id=row['exposure'],target=row['outcome'],target_kind='impairment',citation=paper['citation'],
            claim=row['claim'],proposal_label=row['exposure']+' → '+row['outcome'],proposal_origin=origin,
            clinical_holds=holds,clinical_statement_status='requires_human_review',relationship=row['relationship'],
            direction=row['direction'],strength='not_assessed',population=row['population'],time_post_onset=row['timing'],
            comparator=row['comparison'],effect_estimate=row['estimate'],evidence_type=row['evidence_type'],
            analysis_key=row['analysis_key'],limitations=row['limitations'],source_passages=row['source_passages'],
            outcome_measurement=dict(status='requires_human_review',instruments=[],note=row['measurement']),
            extraction_provenance=result['provenance'],independent_source_review=[x for x in result.get('independent_reviews',[]) if x['analysis_key']==row['analysis_key']])
        flags=[dict(id='source_verification',note='Check this atomic result against the original Methods, Results and table/figure, including direction, estimate, uncertainty, comparison and timing.'),
            dict(id='completeness',note='Check all Results, tables and figures, including null and adjusted analyses. A checked candidate does not establish complete extraction.')]
        individual=result['checks'][row['analysis_key']]
        if individual:flags.append(dict(id='independent_check',note='Resolve the independent source-check concerns for this finding: '+' '.join(individual)))
        f['sample']=dict(population=row['population'],time_post_onset=row['timing'])
        f['notes']='Comparison: '+row['comparison']+'; estimate: '+row['estimate']+'; qualifications: '+'; '.join(row['limitations'])
        f['source_check']=dict(checked_by='Independent local writer and checker; not an approval',date=dt.date.today().isoformat(),
            scope='Full main-paper text and original page images. Each proposed result was checked for passage location, analysis, direction, numbers, measurement, qualifications and omissions.',
            corrections=audit.get('checks',[]),remaining=individual+result['source_conflicts']+result['unresolved']+result['missing_results'])
        digest='sha256:'+hashlib.sha256(json.dumps(dict(finding=f,flags=flags,pdf=paper['sha256']),sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        bindings[path]=dict(digest=digest,findings=[uid],obligations=[x['id'] for x in flags],reviewer_marks=flags,
            approval_requires_passages=True,passage_counts={uid:len(f['source_passages'])},quality_version=result['provenance']['version'])
        findings.append(f)
    return dict(schema='shared-review-v1',chapter='dysphagia',paper=paper,findings=findings,bindings=bindings,
        extraction_audit=dict(study_type=result['study_type'],source_dispositions=result['source_dispositions'],
        missing_results=result['missing_results'],source_conflicts=result['source_conflicts'],unresolved=result['unresolved'],approved=False))

def register(result_path,cache,upload=False):
    result=json.loads(result_path.read_text());key=result['paper']['key']
    registry=ROOT/'chapters/dysphagia/packets'/f'{key}.json'
    previous=json.loads(registry.read_text())
    if previous['paper']['sha256']!=result['paper']['pdf_sha256']:raise ValueError('Original source changed')
    audit_path=ROOT/'logs/source-review/dysphagia-20261204.json'
    audit=json.loads(audit_path.read_text())['papers'].get(key,{}) if audit_path.exists() else {}
    value=packet(result,previous,audit)
    annotated,report=annotated_packet(value,result['paper']['pdf'],cache/key)
    if upload:
        os.environ.setdefault('CLOUDFLARE_ACCOUNT_ID',json.loads((ROOT/'deployment/open-access.json').read_text())['account_id'])
        r2=R2('dysphagia-kb-private')
        if annotated:
            payload=annotated.read_bytes();remote='review-aids/clinical-'+result['provenance']['version']+'/'+key+'/assets/'+hashlib.sha256(payload).hexdigest()+'.pdf'
            r2.call('PUT',remote,payload,content_type='application/pdf')
            if r2.call('GET',remote)!=payload:raise ValueError('PDF upload verification failed')
            value['paper'].update(pdf='/'+remote,annotated_pdf='/'+remote,annotation_passages_placed=len(report['placed']),annotation_passages_missed=len(report['missed']))
        # Original packets, source PDFs, saved work and decisions are untouched.
        write_json(registry,value)
    else:write_json(cache/key/'preview-packet.json',value)
    print(key,len(value['findings']),'drafts;',len(report['placed']),'passages highlighted;',len(report['missed']),'not located;', 'registered' if upload else 'preview')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('results',type=Path);p.add_argument('--cache',type=Path,required=True);p.add_argument('--upload',action='store_true');a=p.parse_args()
    for path in sorted(a.results.glob('*/result.json')):register(path,a.cache,a.upload)
