"""Local, source-bound independent review for routine Dysphagia predictors.

Every successful publication requires three complete source reviews, the original
PDF hash, exact passage checks, and the shared chapter approval validator.
"""
import argparse
import datetime as dt
import hashlib
import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from chapter_review import apply_record, validate, write_json
from review_identity import independent

ROOT = Path(__file__).resolve().parents[1]
CHECKS = ('claim_supported', 'numbers_match', 'population_timing_match',
          'measurement_scope_match', 'noncausal_interpretation',
          'limitations_preserved', 'all_pages_reviewed', 'tables_figures_reviewed',
          'no_material_conflict_or_omission')


def number_values(text):
    text = str(text).replace('\u2212','-').replace(',', '')
    return {Decimal(n) for n in re.findall(r'(?<![\w.])[+-]?(?:\d+(?:\.\d+)?|\.\d+)', text)}


def numeric_items(vote):
    value=vote.get('numeric_checks') or []
    return list(value.values()) if isinstance(value,dict) else value


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def screening_problem(manifest, paper):
    latest={}
    for row in (manifest.get('screening_snapshot') or {}).get('decisions',[]):
        if str(row.get('id','')).replace('-','_')!=paper.replace('-','_') or row.get('stage')!='full_text':continue
        who=row.get('reviewer','')
        if who not in latest or row.get('date','')>latest[who].get('date',''):latest[who]=row
    if not latest or any(row.get('decision')!='include' for row in latest.values()):
        return 'Paper does not have an unopposed full-text inclusion decision'
    return None


def eligibility(finding):
    reasons = []
    if finding.get('clinical_source_kind') != 'predictor':
        reasons.append('Therapy and anatomical proposals need human review')
    if finding.get('proposal_origin') != 'current_study':
        reasons.append('Not a primary current-study finding')
    if finding.get('clinical_holds') or (finding.get('source_check') or {}).get('remaining'):
        reasons.append('Unresolved source concerns')
    if finding.get('relationship') not in {'association', 'correlational', 'group_difference'}:
        reasons.append('Complex prediction or relationship requires human review')
    if finding.get('strength') == 'strong':
        reasons.append('Strong claim requires human review')
    if not finding.get('claim') or not finding.get('source_passages'):
        reasons.append('Missing claim or source passages')
    return reasons


def source_checks(finding, pdf):
    import pymupdf
    from quote_check import PaperText, grade_quote, FOUND
    failures = []
    with pymupdf.open(pdf) as doc:
        for index, passage in enumerate(finding.get('source_passages') or []):
            page = passage.get('page')
            if not isinstance(page, int) or not 1 <= page <= len(doc):
                failures.append(f'passage {index}: invalid PDF page')
            elif grade_quote(passage.get('quote', ''), PaperText.from_text(doc[page-1].get_text())) not in FOUND:
                failures.append(f'passage {index}: quote not located on cited page')
    return failures


def vote_error(vote, finding, binding, root):
    if vote.get('error') or vote.get('truncated_input') or vote.get('truncated_output'):
        return 'Incomplete model response'
    checks = vote.get('checks') or {}
    if set(checks) != set(CHECKS) or any(checks[k] is not True for k in CHECKS):
        return 'Source checks did not all pass'
    if vote.get('claim_reviewed') != finding['claim']:
        return 'Reviewer did not assess the exact current claim'
    from review_numeric_evidence import source_contains_number
    required = number_values(finding['claim'])
    covered = set()
    for item in numeric_items(vote):
        try:
            claimed, sourced = Decimal(item['claim_number']), Decimal(item['source_number'])
            if item.get('matches') is not True or claimed != sourced:
                return 'A claimed number differs from its source'
            if claimed not in required or not source_contains_number(item.get('source_quote',''),sourced):
                return 'Numeric comparison is not grounded in the claim and quoted source'
            covered.add(claimed)
        except (InvalidOperation,KeyError,TypeError):
            return 'Invalid numeric source comparison'
    if covered != required:
        return 'Not every claimed number was independently checked'
    review = vote.get('review') or {}
    if review.get('verdict') != 'approve' or len(review.get('rationale', '').strip()) < 40:
        return 'No supported approval'
    one = review.get('findings', {}).get(finding['id'], {})
    if one.get('edits') or one.get('passageEdits') or one.get('added'):
        return 'Corrections require a revised packet and fresh review'
    return validate(review, finding, binding, True, root)


def response_schema(finding, binding):
    def obj(properties):
        return dict(type='object', properties=properties, required=list(properties), additionalProperties=False)
    note = dict(type='string', maxLength=2000)
    one = obj(dict(verdict=dict(enum=['agree','disagree','unsure']), concern=note,
        passages=obj({str(i):dict(enum=['fine','unsure','not_in_paper','wrong_page','does_not_support','truncated'])
            for i in range(len(finding['source_passages']))})))
    review = obj(dict(digest=dict(type='string',const=binding['digest']),
        verdict=dict(enum=['approve','agree_defer']), rationale=note,
        marks=dict(type='array',items=dict(type='object'),maxItems=0),
        findings=obj({finding['id']:one}),
        resolutions=obj({key:obj(dict(confirmed=dict(type='boolean'),note=note)) for key in binding['obligations']})))
    numeric = obj(dict(claim_number=dict(type='string'),source_number=dict(type='string'),
        matches=dict(type='boolean'),page=dict(type='integer',minimum=1),source_quote=dict(type='string',minLength=30,maxLength=2000)))
    numbered={}
    for value in sorted(number_values(finding['claim'])):
        item=json.loads(json.dumps(numeric))
        item['properties']['claim_number']={'type':'string','const':str(value)}
        numbered[str(value)]=item
    return obj(dict(claim_reviewed=dict(type='string'),numeric_checks=obj(numbered),
        checks=obj({key:dict(type='boolean') for key in CHECKS}),review=review))


def validate_automatic_audit(root, packet, finding, binding, record, reviewer, audit_path):
    if eligibility(finding):
        return '; '.join(eligibility(finding))
    extractor = (finding.get('draft_writing_provenance') or {}).get('model')
    if not independent('model:'+str(extractor or ''), reviewer):
        return 'Reviewer must be independent of the recorded extractor'
    if not audit_path:
        return 'Missing automatic source-review audit'
    try:
        path = Path(audit_path).resolve()
        path.relative_to((Path(root)/'logs/auto_review/chapters').resolve())
        audit = json.loads(path.read_text())
        if audit['reviewer'] != reviewer or audit['packet_sha256'] != digest(packet) or audit['source_path'] != finding['source_path']:
            return 'Automatic review does not match the current packet or reviewer'
        manifest_path=Path(audit['screening_manifest'])
        manifest=json.loads(manifest_path.read_text())
        if digest(manifest)!=audit['screening_sha256']:
            return 'Screening source changed during review'
        error=screening_problem(manifest,finding['source_path'].split('/')[1])
        if error:return error
        pdf = Path(audit['pdf'])
        if hashlib.sha256(pdf.read_bytes()).hexdigest() != packet['paper']['sha256']:
            return 'Original source PDF changed'
        if source_checks(finding, pdf):
            return 'Source passages need correction'
        votes = audit['votes']
        if len(votes) != 3:
            return 'Three complete independent review passes are required'
        for vote in votes:
            error = vote_error(vote, finding, binding, root)
            if error:
                return error
            numerical = {'source_passages':[dict(page=n['page'],quote=n['source_quote']) for n in numeric_items(vote)]}
            if source_checks(numerical,pdf):
                return 'Numeric evidence was not located on the stated source page'
        if record.get('review') != votes[0]['review']:
            return 'Submitted review differs from the audited review'
        if not audit.get('model_digest') or record.get('_record') != str(path.relative_to(root)):
            return 'Missing model or audit identity'
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return f'Invalid automatic review audit: {exc}'
    return None


def review_finding(packet, finding, pdf, audit_context, model, model_digest, *, execute=False, screening_manifest=None):
    from automatic_approval import require_enabled
    require_enabled(ROOT)
    import pymupdf
    from ollama_client import chat
    binding = packet['bindings'][finding['source_path']]
    screening_sha=digest(json.loads(Path(screening_manifest).read_text())) if screening_manifest else None
    problems = eligibility(finding) + source_checks(finding, pdf)
    if problems:
        return {'path': finding['source_path'], 'status': 'deferred', 'reasons': problems}
    with pymupdf.open(pdf) as doc:
        page_text={i+1:page.get_text() for i,page in enumerate(doc)}
        text = '\n'.join(f'=== PDF PAGE {i} ===\n{value}' for i,value in page_text.items())
        images = [page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5)).tobytes('png') for page in doc]
    template = dict(digest=binding['digest'], verdict='agree_defer', rationale='', marks=[],
        findings={finding['id']:dict(verdict='unsure', concern='', passages={str(i):'unsure' for i in range(len(finding['source_passages']))})},
        resolutions={key:dict(confirmed=False, note='') for key in binding['obligations']})
    prompt = ('Review this finding against the entire original paper. The attached images are ALL PDF pages, in order. '
        'Inspect all Results, tables and figures, as well as the complete source-check audit. '
        'Independently verify every number, population, timing, comparison, measurement definition and limitation. '
        'Approve a routine supported finding when all checks pass; defer material uncertainty or errors. '
        'Workflow pending labels alone are not defects. Finding approval does not certify extraction of every paper result, '
        'but you must look for omitted or conflicting evidence that changes this finding. '
        'Resolve every obligation explicitly from the source, with a substantive note citing pages. '
        'Do not invent missing details. Do not make edits in an approval: request corrections in your rationale instead. '
        'The CURRENT CLAIM at the end is the exact text under review. Earlier audit and extraction text is context, '
        'not a replacement for that claim. A disagreement between the current claim and an older copy is an error. '
        'Return claim_reviewed copied EXACTLY from the current claim, numeric_checks for EVERY distinct number '
        '(including confidence levels) in it, checks (each named boolean), and review. '
        'Each numeric check must give claim_number, source_number, matches, physical PDF page, and a verbatim '
        'source_quote containing the source number. Use decimal strings such as 0.42. Compare rather than silently correct numbers. '
        'For approval use review.verdict="approve", finding verdict="agree", each passage="fine", '
        'and each resolved obligation confirmed=true. Otherwise use agree_defer, unsure, and explain.\n'
        + json.dumps({'checks':{k:False for k in CHECKS}, 'review_template':template,
            'finding':finding, 'binding':binding, 'source_audit':audit_context}, ensure_ascii=False)
        + '\nORIGINAL PAPER TEXT\n' + text
        + '\nCURRENT CLAIM TO REVIEW EXACTLY (do not replace it with an older audit copy):\n'+finding['claim'])
    votes = []
    for seed in (17, 43, 91):
        try:
            response = chat(prompt, model=model, images=images, fmt=response_schema(finding,binding), seed=seed,
                max_tokens=6000, temperature=0.1, think=False, verbose=False)
            vote = json.loads(response['text'])
            vote.update({k:response.get(k) for k in ('truncated_input','truncated_output')})
        except Exception as exc:
            vote = {'error':str(exc)}
        if (vote.get('review',{}).get('verdict')=='approve'
                and vote.get('claim_reviewed')==finding['claim']
                and all(vote.get('checks',{}).get(k) is True for k in CHECKS)):
            from review_evidence_normalization import normalize_item
            for numeric in numeric_items(vote):
                numeric.update(normalize_item(numeric,page_text.get(numeric.get('page'),''),finding.get('source_passages') or []))
        votes.append(vote)
        print('  pass',len(votes),':',vote_error(vote,finding,binding,ROOT) or 'approve',flush=True)
    stamp = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    path = ROOT/'logs/auto_review/chapters'/finding['source_path']/f'{stamp}.json'
    audit = dict(reviewer='model:'+model, model_digest=model_digest, packet_sha256=digest(packet),
        source_path=finding['source_path'], pdf=str(pdf), pdf_sha256=packet['paper']['sha256'],
        timestamp=stamp, votes=votes)
    if screening_manifest:
        audit.update(screening_manifest=str(screening_manifest),screening_sha256=screening_sha)
    write_json(path, audit)
    errors = [vote_error(v, finding, binding, ROOT) for v in votes]
    if any(errors):
        return dict(path=finding['source_path'], status='deferred', reasons=errors, audit=str(path))
    record = dict(id=finding['source_path'], chapter='dysphagia', _record=str(path.relative_to(ROOT)), review=votes[0]['review'])
    status, message = apply_record(ROOT, record, 'model:'+model, True, execute, True, automatic_audit=path)
    return dict(path=finding['source_path'], status=status if execute or status in {'blocked','stale'} else 'validated_dry_run', message=message, audit=str(path))


def main():
    import urllib.request
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('--batch', type=Path, required=True)
    parser.add_argument('--model', default='qwen3.8:27b')
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--limit', type=int)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    manifest = json.loads((args.batch/'manifest.json').read_text())
    sources = {p['key']:p for p in manifest['papers']}
    with urllib.request.urlopen('http://localhost:11434/api/tags') as response:
        models = json.load(response)['models']
    installed = next(m for m in models if m['name'] == args.model)
    results = json.loads(args.out.read_text()) if args.out.exists() else []
    completed={row.get('path') for row in results if row.get('status') not in {'pending'}}
    results=[row for row in results if row.get('status')!='pending']
    reviewed = 0
    for packet_path in sorted((ROOT/'chapters/dysphagia/packets').glob('*.json')):
        packet = json.loads(packet_path.read_text())
        screening=screening_problem(manifest,packet_path.stem)
        if screening:
            results.append(dict(paper=packet_path.stem,status='screening_hold',reason=screening));continue
        source = sources.get(packet_path.stem)
        if not source:
            results.append(dict(paper=packet_path.stem, status='missing_source_manifest')); continue
        pdf = Path(source['pdf'])
        if not pdf.exists() or hashlib.sha256(pdf.read_bytes()).hexdigest() != packet['paper']['sha256']:
            results.append(dict(paper=packet_path.stem, status='source_hash_mismatch')); continue
        audit_path = args.batch/'review'/packet_path.stem/'audit.json'
        if not audit_path.exists():
            results.append(dict(paper=packet_path.stem, status='missing_source_audit')); continue
        context = json.loads(audit_path.read_text())
        for finding in packet['findings']:
            if finding['source_path'] in completed:continue
            canonical = ROOT/'chapters/dysphagia/approved'/packet_path.stem/(finding['id']+'.json')
            if canonical.exists():
                results.append(dict(path=finding['source_path'],status='already_approved')); continue
            reasons = eligibility(finding)
            if reasons:
                results.append(dict(path=finding['source_path'],status='human_review',reasons=reasons)); continue
            if args.limit is not None and reviewed >= args.limit:
                results.append(dict(path=finding['source_path'],status='pending')); continue
            print('Reviewing',finding['source_path'],flush=True)
            result = review_finding(packet,finding,pdf,context,args.model,installed['digest'],execute=args.execute,
                screening_manifest=args.batch/'manifest.json')
            results.append(result); reviewed += 1
            write_json(args.out, results)
            print(result['status'],flush=True)
    write_json(args.out, results)


if __name__ == '__main__':
    main()
