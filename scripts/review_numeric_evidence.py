"""Require explicit source evidence for numeric claims, beyond a model's yes/no vote."""
import re
from decimal import Decimal, InvalidOperation
from quote_check import PaperText, grade_quote, FOUND


# PDF text layers use these glyphs for both unary signs and range punctuation.
DASHES = '-‐‑‒–—﹘﹣－'
MINUS_SIGNS = DASHES + '−'
PLUS_SIGNS = '+﹢＋'


def _tail_exposes_signed_number(tail):
    """Detect letter/operator contamination followed by a signed numeric suffix in O(n)."""
    span = re.match(r'\s*[A-Za-z_.][A-Za-z_.+*/^\s-]*', tail)
    if not span or not re.match(r'\d', tail[span.end():]):
        return False
    head = span.group(0)
    if head.endswith('.'):
        head = head[:-1]
    head = head.rstrip()
    return bool(head and head[-1] in '+-')


def scientific_text(value):
    """Normalize whole scientific expressions, or quarantine the entire text.

    A failed lexical token is not searched again for numeric suffixes. Spaces
    around e and its sign are readable; repeated markers, contaminated/truncated
    exponents and split numeric components require source inspection.
    """
    text = str(value).translate(str.maketrans(
        {**{c: '-' for c in MINUS_SIGNS}, **{c: '+' for c in PLUS_SIGNS}}))
    mantissa = r'(?:\d+(?:\.\d+)?|\.\d+)'
    marker = re.compile('(' + mantissa + r')(?P<bridge>[A-DF-Za-df-z+*/^-]*|\s*[+*/^-]\s*)'
                        r'(?P<gap>\s*)[eE]')
    replacements = []
    for match in marker.finditer(text):
        tail = text[match.end():]
        # Ordinary prose such as "36 English speakers" or "3 examples" is
        # not an exponent. Attached forms (1ex-3) are damaged numeric tokens.
        if match['gap'] and not match['bridge'] and re.match(r'[A-Za-z_]|\.g\.', tail):
            # A word-looking prefix must not expose a later exponent sign as
            # an independent statistic ("1 ex-3", "1 ex -x-3"). Quarantine
            # suspicious fragments before granting the ordinary-prose exemption.
            if _tail_exposes_signed_number(tail):
                return text, True
            continue
        if match['bridge']:
            prefix = text[:match.start()]
            hyphen_word = (
                not match['gap']
                and re.fullmatch(r'-[A-Za-z]+', match['bridge'])
                and (not tail or re.match(r'[A-Za-z]|\s+[A-Za-z]|[,.;:)\]]', tail))
            )
            ident_word = (
                bool(re.search(r'[A-Za-z_]$', prefix))
                and not re.match(r'\s*(?:[+-]|\d|\.\d)', tail)
            )
            if (hyphen_word or ident_word) and not re.match(r'\s*(?:[+-]|\d|\.\d)', tail):
                continue
            return text, True
        prefix = text[:match.start()]
        if re.search(r'(?:[\w.]|[\d.]\s+|[\d.][+*/^-]\s*|[+-]\s*[+-]\s*)$', prefix):
            return text, True
        exponent = re.match(r'\s*([+-]?)\s*(\d+)', tail)
        if not exponent:
            return text, True
        remainder = tail[exponent.end():]
        if (re.match(r'[\w+*/^-]|\.\d', remainder)
                or re.match(r'\s+(?:\d|\.\d|[eE](?![A-Za-z_]))', remainder)):
            return text, True
        replacements.append((match.start(), match.end() + exponent.end(),
                             match[1] + 'e' + exponent[1] + exponent[2]))
    original = str(value).translate(str.maketrans({c: '+' for c in PLUS_SIGNS}))
    for start, end, replacement in reversed(replacements):
        original = original[:start] + replacement + original[end:]
    text = original
    return text, False


def _scan_numbers(value):
    if isinstance(value, bool) or value is None:
        return set(), False
    text, damaged = scientific_text(value)
    if damaged:
        return set(), True
    # Recognize conventional ranges before normalizing signs. A comma/space
    # pair followed by a unary sign stays signed. Mathematical minus is never
    # converted into a range separator.
    text = re.sub(r'(?<=\d)[' + re.escape(DASHES) + r'](?=[' + re.escape(MINUS_SIGNS) + r'+]?(?:\d|\.\d))', ' to ', text)
    text = re.sub(r'(?<![\w.])(\d+)\s+[' + re.escape(DASHES) +
                  r']\s+(?=\d+(?![\d.]))', r'\1 to ', text)
    text = text.translate(str.maketrans({char: '-' for char in MINUS_SIGNS}))
    text = re.sub(r'(?<=\d),(?=\d{3}(?:\D|$))', '', text)
    text = re.sub(r'([+-])\s*\(\s*((?:\d+(?:\.\d+)?|\.\d+)(?:[eE](?:\s*[+-])*\s*\d*)?)\s*\)', r'\1\2', text)
    # Consume the sign even when attached to a label (r−0.45) or separated
    # from its magnitude. Consume damaged sign clusters without recovering a
    # positive suffix. Exponents belong to the same value, never separate N's.
    # Scan entire lexical tokens, including damaged exponents. Rejecting a
    # token must not make its exponent/sign available as an independent value.
    pattern = (r'(?P<sign>[+-](?:\s*[+-])*\s*)?'
               r'(?P<magnitude>(?:\d+(?:\.\d+)?|\.\d+))'
               r'(?P<exponent>[eE](?:\s*[+-])*\s*\d*)?')
    result = set()
    malformed = False
    for match in re.finditer(pattern, text):
        sign = re.sub(r'\s+', '', match['sign'] or '')
        exponent = re.sub(r'\s+', '', match['exponent'] or '')
        before = text[:match.start()]
        after = text[match.end():]
        if len(sign) > 1 or (exponent and not re.fullmatch(r'[eE][+-]?\d+', exponent)):
            malformed = True
            continue
        if not sign and before and re.search(r'[\w.+-]$', before):
            continue
        if re.match(r'\w|\.\d', after):
            continue
        result.add(Decimal(sign + match['magnitude'] + exponent))
    return result, malformed


def numbers(value):
    return _scan_numbers(value)[0]


def source_contains_number(quote, value):
    """Match an exact numeral or an English cardinal from zero to ninety-nine."""
    value=Decimal(value)
    if scientific_text(quote)[1]:return False
    if value in numbers(quote):return True
    if value!=value.to_integral_value() or not 0<=value<100:return False
    units=['zero','one','two','three','four','five','six','seven','eight','nine','ten',
           'eleven','twelve','thirteen','fourteen','fifteen','sixteen','seventeen','eighteen','nineteen']
    tens=['','','twenty','thirty','forty','fifty','sixty','seventy','eighty','ninety']
    normalized=re.sub(r'['+re.escape(DASHES)+r'\s]+',' ',str(quote).casefold())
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



def _iter_claim_fields(fm):
    def walk(fid, path, value):
        if isinstance(value, dict):
            for key, item in value.items():
                yield from walk(fid, path + '.' + key, item)
        elif isinstance(value, list):
            for index, item in enumerate(value):
                yield from walk(fid, path + '.' + str(index), item)
        else:
            yield fid, path, value
    for f in fm.get('findings') or []:
        for path, value in [
            ('claim', f.get('claim')),
            ('sample.n', (f.get('sample') or {}).get('n')),
            ('sample.time_post_onset', (f.get('sample') or {}).get('time_post_onset')),
            ('statistics', f.get('statistics')),
        ]:
            yield from walk(f['id'], path, value)


def requirements(fm):
    result = []
    for fid, path, value in _iter_claim_fields(fm):
        for number in sorted(numbers(value)):
            result.append(dict(finding_id=fid, field=path, claim_number=str(number)))
    return result


def malformed_fields(fm):
    result = []
    for fid, path, value in _iter_claim_fields(fm):
        if _scan_numbers(value)[1]:
            result.append(dict(finding_id=fid, field=path, value=value))
    return result


SCHEMA={'type':'array','items':{'type':'object','additionalProperties':False,
    'required':['finding_id','field','claim_number','source_number','matches','page','source_quote'],
    'properties':{'finding_id':{'type':'string'},'field':{'type':'string'},'claim_number':{'type':'string'},
        'source_number':{'type':'string'},'matches':{'type':'boolean'},'page':{'type':'integer','minimum':1},
        'source_quote':{'type':'string','minLength':30}}}}


def glyph_number(quote, value, field):
    """Only sample n and explicitly named p thresholds may omit an operator.

    Never recover a sign for r/t/z/beta or any other statistic.
    """
    marker = 'nN' if field == 'sample.n' else 'pP' if ('threshold' in field or field.endswith('.p') or field.endswith('.p_value')) and 0 < value < 1 else ''
    if not marker:
        return False
    return any(Decimal(m) == value for m in re.findall(r'(?<!\w)['+marker+r'](\d+(?:\.\d+)?|\.\d+)(?![\w.])', quote))


def validate(parsed,fm,paper_text):
    if not isinstance(parsed,dict) or parsed.get('overall_verdict')!='approve':return []
    problems=[dict(
        code='numeric_claim_malformed',
        detail=f"malformed or ambiguous numeric text in draft field {row['field']}; cannot verify numeric obligations automatically",
        finding_id=row['finding_id'],
        field=row['field'],
        claim_number=None,
        page=None,
        source_quote=None,
    ) for row in malformed_fields(fm)]
    expected={(r['finding_id'],r['field'],Decimal(r['claim_number'])) for r in requirements(fm)}
    if not expected:return problems
    evidence=parsed.get('numeric_evidence')
    if not isinstance(evidence,list):
        problems.append(dict(code='numeric_evidence_missing', detail='numeric source evidence missing', finding_id=None, field=None, claim_number=None, page=None))
        return problems
    papers={}
    chunks=re.split(r'######## PAPER (\S+) ########',paper_text)
    for i in range(1,len(chunks),2):papers[chunks[i]]=chunks[i+1]
    findings={f['id']:f for f in fm.get('findings') or []}
    seen=set()
    item = {}
    def problem(detail, code='numeric_evidence_invalid'):
        row = item if isinstance(item, dict) else {}
        problems.append(dict(code=code, detail=detail, **{key:row.get(key) for key in ('finding_id','field','claim_number','page','source_quote')}))
    for item in evidence:
        try:
            claimed=Decimal(item['claim_number']);sourced=Decimal(item['source_number'])
            key=(item['finding_id'],item['field'],claimed)
            if key not in expected or key in seen:
                problem('numeric evidence has an unexpected or duplicated field');continue
            seen.add(key)
            if item.get('matches') is not True or claimed!=sourced:
                problem('claimed number differs from the source: '+str(key));continue
            quote=item.get('source_quote','')
            if scientific_text(quote)[1]:
                problem('malformed or ambiguous scientific notation; inspect the original source',
                        'numeric_text_layer_damaged')
                continue
            endpoint = r'(?:\d+(?:\.\d+)?|\.\d+)(?:[eE]\s*[+−-]?\s*\d+)?'
            ambiguous_ranges = re.finditer('(' + endpoint + r')\s+[' + re.escape(DASHES) +
                                           r']\s*[' + re.escape(MINUS_SIGNS) + r'+]?\s*(' + endpoint + ')', quote)
            if any('.' in m[1] or '.' in m[2] or 'e' in m[1].lower() or 'e' in m[2].lower()
                   for m in ambiguous_ranges):
                problem('spaced dash between decimal values could be a range or a unary sign; inspect the source',
                        'numeric_text_layer_damaged')
                continue
            if not source_contains_number(quote,sourced):
                if glyph_number(quote, sourced, item['field']):
                    item['text_layer_note'] = 'operator glyph missing in PDF text layer; operator not inferred'
                else:
                    damaged = re.search(r'(?<!\w)(?:r|t|z|β|beta|OR)[+-]?(?:\d|\.\d)', quote, re.I)
                    problem('numeric source quote does not contain the compared number',
                            'numeric_text_layer_damaged' if damaged else 'numeric_evidence_invalid')
                    continue
            citation=findings[item['finding_id']].get('citation')
            text=papers.get(citation,paper_text if len(findings)==1 and not papers else '')
            pages=re.split(r'=== PAGE (\d+) ===',text)
            page_map={int(pages[i]):pages[i+1] for i in range(1,len(pages),2)}
            source=page_map.get(item.get('page'),'')
            if not source or grade_quote(quote,PaperText.from_text(source)) not in FOUND:
                problem('numeric source quote not found on its cited page')
        except (InvalidOperation,KeyError,TypeError,ValueError):
            problem('invalid numeric source evidence')
    if seen!=expected:problem('not every number in the claim, sample and statistics was checked')
    return problems
