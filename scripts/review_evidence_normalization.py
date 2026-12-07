"""Audited quotation repairs; never change a review judgment or compared value."""
import copy
import re
from decimal import Decimal, InvalidOperation
from quote_check import PaperText, grade_quote, FOUND
from review_numeric_evidence import numbers, source_contains_number


def normalized(text):
    return ' '.join(str(text).casefold().split())


def normalize_item(item, page_text, passages=()):
    result=copy.deepcopy(item)
    quote=item.get('source_quote','')
    try:
        value=Decimal(item['source_number'])
        if item.get('matches') is not True or value!=Decimal(item['claim_number']):return result
    except (KeyError,InvalidOperation,TypeError):return result
    if not page_text or not isinstance(quote,str):return result
    found=lambda q: grade_quote(q,PaperText.from_text(page_text)) in FOUND
    replacement=None;reason=None
    if not found(quote):
        pattern=r'\s*'.join(re.escape(c) for c in quote if not c.isspace())
        match=re.search(pattern,page_text,re.I) if len(quote)>=30 else None
        if match and source_contains_number(match.group(0),value) and found(match.group(0)):
            replacement=match.group(0);reason='restored literal PDF whitespace; other characters unchanged'
        # Remove only a literal prefix duplicated at the end, not arbitrary words.
        for end in range(10,len(quote)//3+1):
            prefix=quote[:end].strip();rest=quote[end:].strip()
            if rest.endswith(prefix) and source_contains_number(rest,value) and found(rest):
                replacement=rest;reason='removed duplicated suffix at start of quotation';break
    elif not source_contains_number(quote,value):
        role='sample' if str(item.get('field','')).startswith('sample.') else 'claim'
        candidates=[p.get('quote','') for p in passages
            if p.get('page')==item.get('page') and p.get('supports')==role
            and normalized(quote) in normalized(p.get('quote',''))
            and source_contains_number(p.get('quote',''),value)
            and len(p.get('quote',''))<=2000 and found(p.get('quote',''))]
        if candidates:
            replacement=min(candidates,key=len);reason='expanded to already reviewed source passage on same page'
    if replacement:
        result.update(source_quote=replacement,original_source_quote=quote,evidence_normalization=reason)
    return result


def normalize_review(parsed,fm,paper_text):
    result=copy.deepcopy(parsed)
    if not isinstance(result,dict) or result.get('overall_verdict')!='approve':return result
    chunks=re.split(r'######## PAPER (\S+) ########',paper_text)
    papers={chunks[i]:chunks[i+1] for i in range(1,len(chunks),2)}
    findings={f['id']:f for f in fm.get('findings') or []}
    for i,item in enumerate(result.get('numeric_evidence') or []):
        finding=findings.get(item.get('finding_id'),{})
        text=papers.get(finding.get('citation'),paper_text if len(findings)==1 and not papers else '')
        parts=re.split(r'=== PAGE (\d+) ===',text)
        pages={int(parts[j]):parts[j+1] for j in range(1,len(parts),2)}
        result['numeric_evidence'][i]=normalize_item(item,pages.get(item.get('page'),''),finding.get('source_passages') or [])
    return result
