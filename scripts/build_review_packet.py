"""Adapt unapproved source proposals to the shared reviewer. No evidence is approved."""
import hashlib,json,re
from dysphagia_quality import issues, statement_sources, valid_statement, VERSION, BLOCKING_CODES

def packet(paper, directory, prefix):
    evidence=json.loads((directory/'evidence.json').read_text())
    proposals=json.loads((directory/'proposals.json').read_text())
    audit=json.loads((directory/'audit.json').read_text())
    passages={p['evidence_id']:p['source'] for p in evidence['passages']}
    source_records={p['evidence_id']:p for p in evidence['passages']}
    citation='@'+paper['key']; findings=[]; bindings={}
    def selected(ids,supports):
        return [{'quote':passages[i]['text'],'page':passages[i]['page'],'supports':supports,'source_id':i} for i in dict.fromkeys(ids) if i in passages]
    for unit in proposals['units']:
        if not re.fullmatch(r'U[0-9]+',unit['id']): raise ValueError('Invalid proposal ID')
        uid=unit['id']; path=f"dysphagia/{paper['key']}/{uid}"
        outcome=unit.get('outcome',{}).get('text') or 'Outcome requires source review'
        exposure=unit.get('exposure',{}).get('text') or 'Exposure requires source review'
        measure=unit.get('swallowing_measurement') or {}
        # Do not turn whole model-selected passages into instrument names or claim
        # they are verified definitions. Keep their exact text with source locators.
        details=[]
        for group,title in [('swallowing_measurement','Swallowing assessment'),('exposure_measurement','Predictor or grouping measurement')]:
            for name,value in (unit.get(group) or {}).items():
                if isinstance(value,dict) and value.get('text'):
                    source=passages.get(value.get('source_id'),{})
                    details.append({'label':f"{title}: {name.replace('_',' ')}",'quote':value['text'],'page':source.get('page'),'source_id':value.get('source_id')})
        ids=unit.get('evidence_ids',[]); qualifiers=unit.get('qualifier_ids',[])
        context=list(dict.fromkeys(unit.get('context_ids',[])+statement_sources(unit)))
        source=selected(ids,'claim')+selected([i for i in qualifiers if i not in ids],'limitation')+selected([i for i in context if i not in ids+qualifiers],'method')
        f={'id':uid,'source_path':path,'source_status':'in_review','source_id':exposure,'source_kind':'proposal','citation':citation,
           'target':outcome,'target_kind':unit.get('clinical_target_kind','unverified'),
           'clinical_source_kind':unit.get('clinical_source_kind','proposal'),
           'proposal_label':f"{exposure} → {outcome}",
           'claim':unit['clinical_statement']['text'] if valid_statement(unit,passages) else '',
           'clinical_statement_status':'unverified' if valid_statement(unit,passages) else 'not_written',
           'clinical_statement_sources':unit.get('clinical_statement',{}),
           'draft_writing_provenance':unit.get('statement_provenance',{}),
           'source_check':{'checked_by':'agent:codex source correction; not approval' if unit.get('statement_provenance',{}).get('source_correction') else 'Draft writer; not approval','scope':'Existing extracted evidence and original page images for this proposal. Whole-paper completeness still requires review.','remaining':unit.get('statement_source_concerns',[]),'corrections':unit.get('source_corrections',[])},
           'clinical_holds':[x for x in issues(unit,source_records) if x['id'] in BLOCKING_CODES],
           'relationship':unit.get('relation',''),'direction':unit.get('direction',''),'strength':'',
           'source_passages':source,'outcome_measurement':{'status':'needs_source_review','instruments':[]},
           'measurement_details':details,'proposal_origin':unit.get('origin','unverified'),'proposal_result':unit.get('result_status','unverified'),
           'audit_url':'/'+prefix+'audit.json','original_record_url':'/'+prefix+'proposals.json'}
        flags=issues(unit,source_records)+[{'id':'interpretation','note':'Verify the proposed relationship, direction, population and timing against the original Results. If this is a review, distinguish its synthesis from findings of cited primary studies.'},
               {'id':'measurement','note':'Verify the swallowing assessment, score definition, bolus conditions, timing, denominator and analysis unit. Record any corrections in the finding or measurement fields.'},
               {'id':'completeness','note':'Check the whole paper’s Results, all tables and figures, and the detailed audit for omitted, suppressed or conflicting results. Reviewing the displayed proposals alone does not establish completeness.'}]
        if unit.get('flags'):flags.append({'id':'extraction_checks','note':'Resolve the extraction-specific concerns shown in the detailed source-check record.','details':unit['flags']})
        digest=hashlib.sha256(json.dumps({'finding':f,'unit':unit,'audit':audit,'pdf':paper['pdf_sha256']},sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        bindings[path]={'digest':digest,'findings':[uid],'obligations':[x['id'] for x in flags],'reviewer_marks':flags,'approval_requires_passages':True,'passage_counts':{uid:len(source)},
                        'clinical_claim_requirements':{uid:{'claim':f['claim'],'label':f['proposal_label'],'origin':f['proposal_origin'], 'exposure':exposure,'target':outcome, 'holds':f['clinical_holds']}},'quality_version':VERSION}
        findings.append(f)
    pdf='/'+prefix+'assets/'+paper['pdf_sha256']+'.pdf'
    return {'schema':'shared-review-v1','chapter':'dysphagia','paper':{'citation':citation,'title':paper['title'],'id':paper['record_id'],'pdf':pdf,'sha256':paper['pdf_sha256']},'findings':findings,'bindings':bindings}
