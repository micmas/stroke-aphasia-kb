"""Complete source-checkable draft fields, then request independent approval.

This does not clear scientific or human review concerns. A local extraction model
must resolve each machine-preparation flag from the whole original PDF before a
revised draft can enter the normal independent, three-pass approval workflow.
"""
import argparse
import copy
import datetime as dt
import hashlib
import json
import re
from pathlib import Path
import yaml
import auto_review as ar
from chapter_auto_review import source_checks

PREPARATION_FLAGS = {'core_profile_machine_prepared','core_text_check_only','pdf_visual_review_pending'}
_CORE_UNTRANSCRIBED_SAMPLE = 'Not transcribed; confirm from the original PDF population and timing passages.'
_CORE_UNTRANSCRIBED_NOTES = 'Additional metadata has not been transcribed; review the pending-field flags before approval.'


def repairable(flag):
    return flag in PREPARATION_FLAGS or flag.startswith('not_transcribed:') or flag.startswith('proposed_concept:')


def correction_schema(finding, required):
    from aphasia_kb import PHASE_VOCAB, DIRECTION_VOCAB, STRENGTH_VOCAB, RELATIONSHIP_VOCAB, METHOD_VOCAB, REGION_DEF_KIND_VOCAB, REFERENCE_SPACE_VOCAB, DESIGN_VOCAB, EVIDENCE_VOCAB, SUPPORTS_VOCAB
    def obj(properties):
        return dict(type='object',properties=properties,required=list(properties),additionalProperties=False)
    def shape(value):
        if isinstance(value,dict):return dict(type='object',properties={k:shape(v) for k,v in value.items()},required=list(value))
        if isinstance(value,list):return dict(type='array',items=shape(value[0]) if value else dict(type='string'))
        if isinstance(value,bool):return dict(type='boolean')
        if isinstance(value,int):return dict(type=['integer','null'])
        if isinstance(value,float):return dict(type=['number','null'])
        return dict(type=['string','null']) if value is None else dict(type='string')
    fields={key:shape(value) for key,value in finding.items() if key not in {'provenance','edits','review'}}
    fields.update({key:dict(const=finding[key]) for key in ('id','citation','target','target_kind')})
    fields.setdefault('sample',dict(type='object',properties={},required=[]))
    fields['sample']['properties']['phase']=dict(enum=sorted(PHASE_VOCAB))
    fields.update(claim=dict(type='string'),method=dict(enum=sorted(METHOD_VOCAB)),
        strength=dict(const=finding.get("strength")),direction=dict(enum=sorted(DIRECTION_VOCAB)),
        relationship=dict(enum=sorted(RELATIONSHIP_VOCAB)))
    if 'outcome_measurement' in fields:
        props=fields['outcome_measurement']['properties']
        props['status']=dict(enum=['identified','needs_source_review','not_applicable'])
        props['instruments']=dict(type='array',items=dict(type='object',properties={'name':dict(type='string',minLength=1,pattern=r'\S')},required=['name']))
    if 'region_definition' in fields:
        fields['region_definition']['properties']['kind']=dict(enum=sorted(REGION_DEF_KIND_VOCAB))
    import lesion_mapping as lm
    if 'design' in fields:fields['design']=dict(enum=sorted(DESIGN_VOCAB))
    fields['evidence_quality']=dict(enum=sorted(EVIDENCE_VOCAB))
    fields['sample']['properties']['n']=dict(type=['integer','string','null'])
    if 'imaging_details' in fields:
        props=fields['imaging_details']['properties']
        props['reference_space']=dict(enum=sorted(REFERENCE_SPACE_VOCAB))
        props['atlases_used']=dict(type='array',items=dict(type='string'))
        if 'modalities' in props:
            props['modalities']=dict(type='array',items=dict(type='object',properties={'modality':dict(type='string')},required=['modality']))
    if 'lesion_mapping' in fields:
        props=fields['lesion_mapping']['properties']
        for key,vocab in [('analysis',lm.ANALYSIS_VOCAB),('lesion_volume_correction',lm.VOLUME_VOCAB),('multiple_comparisons',lm.CORRECTION_VOCAB)]:
            props[key]=dict(enum=sorted(vocab))
        props['n_analysed']=dict(anyOf=[dict(type='integer',minimum=1),dict(const='not_reported')])
    if 'source_passages' in fields:
        props=fields['source_passages']['items'].setdefault('properties',{})
        props['supports']=dict(enum=sorted(SUPPORTS_VOCAB));props['page']=dict(type='integer',minimum=1)
        props.setdefault('quote',dict(type='string',minLength=20));props.setdefault('section',dict(type='string'))
        fields['source_passages']['items']['type']='object'
        fields['source_passages']['items']['required']=list(props)
    finding_schema=obj(fields)
    resolution=obj(dict(resolved=dict(type='boolean'),pages=dict(type='array',minItems=1,items=dict(type='integer',minimum=1)),
        note=dict(type='string',minLength=60)))
    return obj(dict(decision=dict(enum=['ready','defer']),reason=dict(type='string'),
        resolutions=obj({flag:resolution for flag in required}),corrected_finding=finding_schema))


def phase_problem(finding):
    from phase import band_of
    sample=finding.get('sample') or {};text=str(sample.get('time_post_onset') or '').lower()
    phase=sample.get('phase')
    if phase in {'mixed','longitudinal','not_reported',None}:return None
    unit=r'(days?|weeks?|months?|years?)'
    match=re.search(r'(\d+(?:\.\d+)?)\s*'+unit+r'?\s*(?:–|-|to)\s*(\d+(?:\.\d+)?)\s*'+unit,text)
    if not match:return None
    factors={'day':1,'week':7,'month':30.4,'year':365}
    lo=float(match[1])*factors[(match[2] or match[4]).rstrip('s')]
    hi=float(match[3])*factors[match[4].rstrip('s')]
    if band_of(lo)!=band_of(hi):
        return 'Observed time range spans recovery phases; verify a mixed sample rather than copying an author study label as a single phase'
    if phase!=band_of(lo):return 'Recovery phase conflicts with the stated time range'
    return None


def existing_findings(citation):
    rows=[]
    for bucket in ('regions','predictors','impairments','therapies','ingredients','reviews'):
        for path in (ar.ROOT/bucket).glob('*.md'):
            fm,_=ar.parse_markdown(path)
            for finding in fm.get('findings') or []:
                if finding.get('citation')==citation:
                    rows.append(dict(path=str(path.relative_to(ar.ROOT)),target=finding.get('target'),claim=finding.get('claim','')))
    return rows


def caveat_problems(old, fixed):
    def retained(before, after):
        if isinstance(before, dict):
            return isinstance(after, dict) and all(key in after and retained(value, after[key]) for key, value in before.items())
        if isinstance(before, list):
            return isinstance(after, list) and all(any(retained(value, new) for new in after) for value in before)
        if before in (None, ''):
            return True
        if isinstance(before, str):
            return isinstance(after, str) and before.strip() in after
        return type(before) is type(after) and before == after
    problems = []
    for field in ('notes', 'author_limitations', 'contradictions', 'confounders_not_controlled'):
        before = old.get(field)
        if not before:
            continue
        after = fixed.get(field)
        if field == 'notes' and isinstance(before, str) and _CORE_UNTRANSCRIBED_NOTES in before:
            parts = [part.strip() for part in before.split(_CORE_UNTRANSCRIBED_NOTES) if part.strip()]
            ok = isinstance(after, str) and (all(part in after for part in parts) if parts else bool(after.strip()))
            if not ok:
                problems.append('Existing source caveat removed from notes; retain it for human review')
        elif not retained(before, after):
            problems.append('Existing source caveat removed from '+field+'; retain it for human review')
    for field in ('population', 'time_post_onset'):
        before = (old.get('sample') or {}).get(field)
        after = (fixed.get('sample') or {}).get(field)
        if isinstance(before, str) and before.strip() == _CORE_UNTRANSCRIBED_SAMPLE:
            if not isinstance(after, str) or not after.strip():
                problems.append('Existing source caveat removed from sample.'+field+'; retain it for human review')
        elif before and not retained(before, after):
            problems.append('Existing source caveat removed from sample.'+field+'; retain it for human review')
    return problems


def prepare(path, model, reviewer, *, execute=False, _attempt=0, _feedback=None):
    if execute:
        from automatic_approval import require_enabled
        require_enabled(ar.ROOT)
    import pymupdf
    from quote_check import find_paper
    from ollama_client import chat
    from review_identity import independent
    from pipeline_files import atomic_write
    original = path.read_bytes(); before = hashlib.sha256(original).hexdigest()
    fm, body = ar.parse_markdown(path)
    if len(fm.get('findings', [])) != 1:
        return dict(status='deferred',reason='Multiple findings need separate source reconciliation')
    old = fm['findings'][0]
    existing=existing_findings(old.get('citation'))
    flags = (old.get('provenance') or {}).get('flags', [])
    if any(not repairable(flag) and flag not in ar.WORKFLOW_FLAGS for flag in flags):
        return dict(status='deferred',reason='Substantive concern needs individual resolution',flags=flags)
    if not independent('model:'+model, 'model:'+reviewer):
        raise ValueError('Correction and approval models must differ')
    pdf = find_paper(old.get('citation'), ar.PAPERS_DIR)
    if not pdf:
        return dict(status='deferred',reason='Original PDF unavailable')
    pdf_hash = hashlib.sha256(pdf.read_bytes()).hexdigest()
    with pymupdf.open(pdf) as doc:
        if len(doc)>40:
            return dict(status='deferred',reason='Long PDF requires separate source review')
        text = '\n'.join(f'=== PDF PAGE {i+1} ===\n{p.get_text()}' for i,p in enumerate(doc))
        images = [p.get_pixmap(matrix=pymupdf.Matrix(1.5,1.5)).tobytes('png') for p in doc]
    required = [flag for flag in flags if repairable(flag)]
    prompt = ('Complete this existing finding from the original paper text and ALL page images, in order. '
        'This is correction, not approval. Preserve the exact finding id, citation, target and target_kind; '
        'do not substitute a different result or change the scientific question. Verify all tables, figures, '
        'If the same scientific finding is already represented in the existing canonical findings, defer for consolidation; '
        'do not paraphrase a duplicate to make it appear new. '
        'numbers, sample denominator and timing, statistical adjustment, limitations, outcome measurement and analysis identity. '
        'Use observed participant timing when reported; keep broader eligibility windows separately in notes. '
        'Use mixed for a range spanning recovery phases; an author calling a study acute does not mean all participants '
        'were within the acute 1–7-day band. Distinguish the full recruited cohort from each analysed denominator. '
        'Record the analysis-specific analysed N in sample.n (not merely the overall recruited cohort N when a subset or outcome-specific N is reported). Check the Discussion and Limitations sections for every author-stated limitation constraining this specific analysis (e.g. lesion-coverage limits, small subgroup/cell N, exploratory caveats, digitized/visual-rating limits) and record them in author_limitations. Ensure method matches the actual exposure/analysis modality (use structural_MRI for MRI/CT visual ratings such as Fazekas/leukoaraiosis/WMH or lesion volume, never behavioral_only), [method] passages quote the analysis method, and [confounders] passages quote actual statistical adjustment/covariates. '
        'Preserve the existing conservative evidence strength; effect magnitude is not evidence certainty. '
        'For a nonanatomical finding, region_definition.kind is not_reported with a not-applicable explanation. '
        'Use the schema vocabulary exactly. If the source says MNI without specifying MNI152 or MNI305, '
        'record reference_space=other and preserve the unspecified MNI label in notes; never guess a template version. '
        'Only actual analysis covariates or explicit design matching belong in confounders_controlled; '
        'a nonsignificant baseline age difference does not establish statistical adjustment. '
        'Fill metadata that was not transcribed only from explicit source evidence. Distinguish not applicable, '
        'not reported and unknown; never turn missing transcription into a claim that a paper did not report it. '
        'Keep nulls and sensitivity results. If any material issue is unresolved, return defer. '
        'Resolve EVERY listed preparation flag with a source-specific explanation and PDF page number(s). '
        'For every required flag (including confounders_not_controlled or any not-applicable field), cite the actual physical Methods or Results PDF page(s) inspected (never leave pages empty). '
        'For outcome_measurement, set status=identified only when instruments contains at least one named instrument/task; otherwise use needs_source_review or not_applicable with instruments=[]. '
        'A not-applicable or not-reported resolution still needs the actual Methods or Results pages inspected, '
        'and an explanation of why that field is inapplicable or unavailable for this specific analysis. '
        'Never leave pages empty or invent a page to satisfy the schema; defer if source support is unavailable. '
        'For proposed_concept flags, verify the unchanged target construct actually corresponds to the tested outcome. '
        'Preserve every existing source_passages quote and physical PDF page verbatim (copy them unchanged); '
        'only append additional verbatim quotes copied from the === PDF PAGE N === text above when needed, '
        'using the physical PDF page N (never journal page numbers). '
        'Even when a PDF page image shows a different glyph or OCR typo (e.g. "46" for ">6" or a control character), keep the exact PDF text-layer string verbatim in source_passages.quote and record the image reading in notes. Do not include provenance or review approvals '
        'in corrected_finding; the caller preserves provenance and records your role. Return JSON: '
        '{"decision":"ready" or "defer","reason":"...","resolutions":{flag:{"resolved":true,"pages":[1],"note":"..."}},'
        '"corrected_finding":{complete corrected finding fields}}. No invented evidence.\n'
        +'\nORIGINAL PAPER\n'+text+'\nCURRENT FINDING AND REQUIRED RESOLUTIONS\n'+json.dumps({'finding':old,'required_resolutions':required,'existing_canonical_findings':existing},ensure_ascii=False))
    if _feedback:
        prompt+='\nA previous attempt was not accepted for the following reasons. Resolve them only from the original source, or defer. Do not invent information to satisfy a check.\n'+json.dumps(_feedback,ensure_ascii=False)
    response = chat(prompt,model=model,images=images,fmt=correction_schema(old,required),max_tokens=12000,temperature=0,think=False,verbose=False)
    malformed=None
    try:result = json.loads(response['text'])
    except (json.JSONDecodeError,TypeError) as exc:
        malformed=str(exc);result=dict(decision='defer',reason='Malformed or incomplete source response')
    stamp = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    audit_path = ar.ROOT/'logs/auto_review/repairs'/path.stem/(stamp+'.json')
    audit = dict(operator='model:'+model,reviewer_model=reviewer,source_pdf_sha256=pdf_hash,
        draft=str(path.relative_to(ar.ROOT)),before_sha256=before,original_frontmatter=fm,
        response=result,attempt=_attempt+1,feedback=_feedback,truncated_input=response.get('truncated_input'),truncated_output=response.get('truncated_output'))
    if malformed:audit.update(parse_error=malformed,raw_response=response.get('text',''))
    problems = []
    if response.get('truncated_input') or response.get('truncated_output') or result.get('decision')!='ready':
        problems.append('Incomplete source correction or unresolved concern')
    for flag in required:
        resolution = (result.get('resolutions') or {}).get(flag, {})
        pages = resolution.get('pages') or []
        if resolution.get('resolved') is not True or len(resolution.get('note','').strip())<30 or not pages or any(type(p) is not int or not 1<=p<=len(images) for p in pages):
            problems.append('Unresolved preparation flag: '+flag)
    fixed = result.get('corrected_finding') or {}
    problems.extend(caveat_problems(old, fixed))
    if fixed.get('strength')!=old.get('strength'):
        problems.append('Evidence strength changed; needs separate review')
    old_content={k:v for k,v in old.items() if k not in {'provenance','edits','review'}}
    if _feedback and fixed==old_content:
        problems.append('No source-based change after feedback; unchanged scientific reviews are not retried')
    normal=lambda value:re.sub(r'\W+',' ',str(value).casefold()).strip()
    if fixed.get('claim') and any(normal(fixed['claim'])==normal(row['claim']) for row in existing):
        problems.append('This claim is already represented in a canonical finding; consolidate rather than add a duplicate')
    for key in ('id','citation','target','target_kind'):
        if fixed.get(key)!=old.get(key):problems.append('Finding identity changed: '+key)
    if not problems:
        fixed.pop('review',None)
        fixed['provenance']=copy.deepcopy(old.get('provenance') or {})
        fixed['provenance'].update(confidence='medium',flags=[f for f in flags if f in ar.WORKFLOW_FLAGS])
        fixed['provenance']['source_repaired_by']='model:'+model
        fixed['edits']=copy.deepcopy(old.get('edits') or [])+[dict(by='model:'+model,date=dt.date.today().isoformat(),reason='Whole-PDF source completion; see '+str(audit_path.relative_to(ar.ROOT)))]
        revised=copy.deepcopy(fm);revised['findings']=[fixed]
        checks=ar.run_deterministic_checks(revised,path)
        tier,reasons=ar.classify_tier(revised,checks,path)
        problems.extend(source_checks(fixed,pdf))
        timing_problem=phase_problem(fixed)
        if timing_problem:problems.append(timing_problem)
        if tier!='A' or ar.compute_verdict(checks,require_pdf_match=True)!=ar.Verdict.ELIGIBLE:
            problems.extend(reasons or ['Revised draft failed deterministic checks'])
            problems.extend(detail for check in checks if check.passed is False for detail in check.details)
        audit['checks']=[c.to_yaml_dict() for c in checks]
    audit['problems']=problems
    if not problems:
        content='---\n'+yaml.safe_dump(revised,sort_keys=False,allow_unicode=True)+'---\n'+body
        audit['after_sha256']=hashlib.sha256(content.encode()).hexdigest()
    atomic_write(audit_path,json.dumps(audit,indent=2,ensure_ascii=False,default=str)+'\n')
    if problems:
        if _attempt==0 and result.get('decision')=='ready' and not response.get('truncated_input') and not any('strength' in p or 'duplicate' in p or 'consolidat' in p or 'new region' in p for p in problems):
            return prepare(path,model,reviewer,execute=execute,_attempt=1,_feedback=problems)
        return dict(status='deferred',reason=result.get('reason'),problems=problems,audit=str(audit_path))
    if not execute:return dict(status='ready_dry_run',audit=str(audit_path))
    if hashlib.sha256(path.read_bytes()).hexdigest()!=before or hashlib.sha256(pdf.read_bytes()).hexdigest()!=pdf_hash:
        return dict(status='stale',reason='Draft or PDF changed during review')
    atomic_write(path,content)
    summary=ar.review_many([path],llm_review=True,require_pdf_match=True,model=reviewer,votes=3)
    if _attempt==0 and path.exists() and not summary.get('n_promoted'):
        report=yaml.safe_load(ar.report_path_for(path).read_text())
        reviews=report['runs'][-1].get('llm_review',{}).get('vote_reviews') or []
        feedback=[]
        for vote in reviews:
            feedback.extend(vote.get('problems') or [])
            parsed=vote.get('parsed') or {}
            if parsed.get('rationale'):feedback.append(parsed['rationale'])
            for finding in parsed.get('per_finding') or []:
                for key in ('concern','omissions'):
                    if finding.get(key) and finding[key]!='none':feedback.append(finding[key])
        if feedback:
            return prepare(path,model,reviewer,execute=execute,_attempt=1,_feedback=list(dict.fromkeys(feedback)))
    return dict(status='reviewed',summary=summary,audit=str(audit_path))


def main():
    parser=argparse.ArgumentParser(__doc__)
    parser.add_argument('--inventory',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--model',default='gemma4:31b')
    parser.add_argument('--reviewer',default='qwen3.8:27b')
    parser.add_argument('--limit',type=int)
    parser.add_argument('--execute',action='store_true')
    args=parser.parse_args()
    rows=json.loads(args.inventory.read_text())
    rows.sort(key=lambda row:(tuple(row.get('citations') or []),row['path']))
    outcomes=json.loads(args.out.read_text()) if args.out.exists() else []
    completed={r['path'] for r in outcomes}
    count=0
    for row in rows:
        if row['path'] in completed:continue
        if args.limit is not None and count>=args.limit:break
        path=ar.ROOT/row['path']
        if not path.exists():continue
        if ar.screening_block(path):
            result=dict(status='screening_hold')
        else:
            print('Source completion:',row['path'],flush=True)
            try:result=prepare(path,args.model,args.reviewer,execute=args.execute)
            except Exception as exc:result=dict(status='failed',reason=str(exc))
        outcomes.append(dict(path=row['path'],**result));count+=1
        from chapter_review import write_json
        write_json(args.out,outcomes)
        print(result.get('status'),flush=True)


if __name__=='__main__':main()
