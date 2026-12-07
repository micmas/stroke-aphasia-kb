"""Require explicit source evidence for numeric claims, beyond a model's yes/no vote."""
import re
from decimal import Decimal, InvalidOperation
from quote_check import PaperText, grade_quote, FOUND


def numbers(value):
    if isinstance(value,bool) or value is None:return set()
    text=str(value).replace('\u2212','-').replace(',','')
    return {Decimal(n) for n in re.findall(r'(?<![\w.])[+-]?(?:\d+(?:\.\d+)?|\.\d+)',text)}


def source_contains_number(quote, value):
    """Match an exact numeral or an English cardinal from zero to ninety-nine."""
    value=Decimal(value)
    if value in numbers(quote):return True
    if value!=value.to_integral_value() or not 0<=value<100:return False
    units=['zero','one','two','three','four','five','six','seven','eight','nine','ten',
           'eleven','twelve','thirteen','fourteen','fifteen','sixteen','seventeen','eighteen','nineteen']
    tens=['','','twenty','thirty','forty','fifty','sixty','seventy','eighty','ninety']
    normalized=re.sub(r'[-–—\s]+',' ',str(quote).casefold())
    unit_words='|'.join(units[:10])
    tens_words='|'.join(tens[2:])
    pattern=r'\b(?:(?:'+tens_words+r')(?: (?:'+unit_words+r'))?|'+ '|'.join(units)+r')\b'
    for match in re.finditer(pattern,normalized):
        before=normalized[:match.start()];after=normalized[match.end():]
        # Do not treat part of a larger or fractional written number as the value.
        if re.search(r'\b(?:hundred|thousand|million|billion|point|minus|negative)(?: and)? $',before):continue
        if re.match(r' (?:hundred|thousand|million|billion|point)\b',after):continue
        if re.match(r' and (?:a )?(?:half|quarter)\b',after):continue
        words=match.group(0).split()
        if words[0] in tens:
            number=10*tens.index(words[0])+(units.index(words[1]) if len(words)>1 else 0)
        else:number=units.index(words[0])
        if number==int(value):return True
    return False



def requirements(fm):
    result=[]
    def add(fid,path,value):
        if isinstance(value,dict):
            for key,item in value.items():add(fid,path+'.'+key,item)
        elif isinstance(value,list):
            for index,item in enumerate(value):add(fid,path+'.'+str(index),item)
        else:
            for number in sorted(numbers(value)):
                result.append(dict(finding_id=fid,field=path,claim_number=str(number)))
    for f in fm.get('findings') or []:
        for path,value in [('claim',f.get('claim')),('sample.n',(f.get('sample') or {}).get('n')),
            ('sample.time_post_onset',(f.get('sample') or {}).get('time_post_onset')),('statistics',f.get('statistics'))]:
            add(f['id'],path,value)
    return result


SCHEMA={'type':'array','items':{'type':'object','additionalProperties':False,
    'required':['finding_id','field','claim_number','source_number','matches','page','source_quote'],
    'properties':{'finding_id':{'type':'string'},'field':{'type':'string'},'claim_number':{'type':'string'},
        'source_number':{'type':'string'},'matches':{'type':'boolean'},'page':{'type':'integer','minimum':1},
        'source_quote':{'type':'string','minLength':30}}}}


def validate(parsed,fm,paper_text):
    expected={(r['finding_id'],r['field'],Decimal(r['claim_number'])) for r in requirements(fm)}
    if not expected:return []
    if not isinstance(parsed,dict) or parsed.get('overall_verdict')!='approve':return []
    evidence=parsed.get('numeric_evidence')
    if not isinstance(evidence,list):return ['numeric source evidence missing']
    papers={}
    chunks=re.split(r'######## PAPER (\S+) ########',paper_text)
    for i in range(1,len(chunks),2):papers[chunks[i]]=chunks[i+1]
    findings={f['id']:f for f in fm.get('findings') or []}
    seen=set();problems=[]
    for item in evidence:
        try:
            claimed=Decimal(item['claim_number']);sourced=Decimal(item['source_number'])
            key=(item['finding_id'],item['field'],claimed)
            if key not in expected or key in seen:
                problems.append('numeric evidence has an unexpected or duplicated field');continue
            seen.add(key)
            if item.get('matches') is not True or claimed!=sourced:
                problems.append('claimed number differs from the source: '+str(key));continue
            quote=item.get('source_quote','')
            if not source_contains_number(quote,sourced):
                problems.append('numeric source quote does not contain the compared number');continue
            citation=findings[item['finding_id']].get('citation')
            text=papers.get(citation,paper_text if len(findings)==1 and not papers else '')
            pages=re.split(r'=== PAGE (\d+) ===',text)
            page_map={int(pages[i]):pages[i+1] for i in range(1,len(pages),2)}
            source=page_map.get(item.get('page'),'')
            if not source or grade_quote(quote,PaperText.from_text(source)) not in FOUND:
                problems.append('numeric source quote not found on its cited page')
        except (InvalidOperation,KeyError,TypeError,ValueError):
            problems.append('invalid numeric source evidence')
    if seen!=expected:problems.append('not every number in the claim, sample and statistics was checked')
    return problems
