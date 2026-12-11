import copy
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from review_numeric_evidence import requirements,validate


def test_numeric_evidence_checks_current_values_and_source_page():
    fm={'findings':[{'id':'f1','citation':'@Paper','claim':'The mean difference was 0.42.','sample':{'n':36}}]}
    text='######## PAPER @Paper ########\n=== PAGE 1 ===\nIn 36 participants, the mean difference was 0.42.'
    result={'overall_verdict':'approve','numeric_evidence':[
        dict(**r,source_number=r['claim_number'],matches=True,page=1,
            source_quote='In 36 participants, the mean difference was 0.42.') for r in requirements(fm)]}
    assert not validate(result,fm,text)
    wrong=copy.deepcopy(fm);wrong['findings'][0]['sample']['n']=3600
    assert validate(result,wrong,text)
    fabricated=copy.deepcopy(result);fabricated['numeric_evidence'][1].update(claim_number='3600',source_number='3600',source_quote='In 3600 participants, the mean difference was 0.42.')
    assert validate(fabricated,wrong,text)
    wrong=copy.deepcopy(result);wrong['numeric_evidence'][0]['page']=2
    assert validate(wrong,fm,text)
    wrong=copy.deepcopy(result);wrong['numeric_evidence'].pop()
    assert validate(wrong,fm,text)
    wrong=copy.deepcopy(result);wrong['numeric_evidence'][0]['source_number']='4.2'
    assert validate(wrong,fm,text)


def test_spelled_cardinals_are_exact_numeric_evidence():
    from review_numeric_evidence import source_contains_number
    assert source_contains_number('Thirty-six English speakers participated.', '36')
    assert source_contains_number('Twelve months after stroke.', '12')
    assert not source_contains_number('Thirty-six English speakers participated.', '3600')
    assert not source_contains_number('Thirty-six English speakers participated.', '3')
    assert not source_contains_number('Thirty-six English speakers participated.', '36.5')
    assert not source_contains_number('Thirty-seven English speakers participated.', '36')


def test_spelled_sample_size_still_requires_correct_page_and_value():
    fm={'findings':[{'id':'f1','citation':'@Paper','sample':{'n':36}}]}
    quote='Thirty-six English speakers participated in the study.'
    text='######## PAPER @Paper ########\n=== PAGE 2 ===\n'+quote
    item=dict(finding_id='f1',field='sample.n',claim_number='36',source_number='36',matches=True,page=2,source_quote=quote)
    assert not validate(dict(overall_verdict='approve',numeric_evidence=[item]),fm,text)
    assert validate(dict(overall_verdict='approve',numeric_evidence=[dict(item,page=1)]),fm,text)
    wrong=copy.deepcopy(fm);wrong['findings'][0]['sample']['n']=3600
    assert validate(dict(overall_verdict='approve',numeric_evidence=[dict(item,claim_number='3600',source_number='3600')]),wrong,text)


def test_cardinal_components_are_not_separate_reported_values():
    from review_numeric_evidence import source_contains_number
    assert not source_contains_number('Thirty-six participants', '6')
    assert not source_contains_number('Thirty-six participants', '30')
    assert not source_contains_number('One hundred and thirty-six participants', '36')
    assert not source_contains_number('One hundred participants', '1')
    assert not source_contains_number('Thirty-six point five', '36')
    assert not source_contains_number('Thirty-six point five', '5')
    assert not source_contains_number('Negative thirty-six', '36')
    assert not source_contains_number('Thirty-six and a half', '36')
    assert source_contains_number('Thirty-six patients and six controls', '6')


def test_signed_ci_pairs_and_separate_statistics_preserve_every_minus():
    from decimal import Decimal
    from review_numeric_evidence import numbers, source_contains_number
    assert numbers('95% CI −0.61, −0.12') == {Decimal(95),Decimal('-.61'),Decimal('-.12')}
    for text in ('r=0.32, −0.45', 'r=0.32 -0.45', 'r=0.32; –0.45'):
        assert numbers(text) == {Decimal('.32'),Decimal('-.45')}
        assert not source_contains_number(text, '.45')
    assert numbers('12-24 months; 1 - 7 days; 2–8 weeks') == {Decimal(n) for n in (12,24,1,7,2,8)}
    assert numbers('n=1,234; r=-0.45') == {Decimal(1234),Decimal('-.45')}


def test_source_ci_sign_reversal_is_rejected_even_when_reviewer_approves():
    quote='The adjusted estimate had a 95% CI −0.61, −0.12 in the final model.'
    fm={'findings':[{'id':'f1','citation':'@Paper','statistics':{'upper':'.12'}}]}
    row=dict(finding_id='f1',field='statistics.upper',claim_number='.12',source_number='.12',matches=True,page=1,source_quote=quote)
    problems=validate({'overall_verdict':'approve','numeric_evidence':[row]},fm,'=== PAGE 1 ===\n'+quote)
    assert problems and problems[0]['code']=='numeric_evidence_invalid'
    fm['findings'][0]['statistics']['upper']='-.12'
    row.update(claim_number='-.12',source_number='-.12')
    assert not validate({'overall_verdict':'approve','numeric_evidence':[row]},fm,'=== PAGE 1 ===\n'+quote)


def test_spaced_and_attached_signs_and_scientific_notation():
    from decimal import Decimal
    from review_numeric_evidence import numbers, MINUS_SIGNS
    for sign in MINUS_SIGNS:
        for fragment in (f'{sign}0.45', f'{sign} 0.45', f'r{sign}0.45',
                         f'({sign} 0.45)', f'{sign}(0.45)', f'{sign}4.5e-1'):
            for separator in (', ', ' ', '; '):
                text = 'r = 0.32' + separator + fragment
                assert numbers(text) == {Decimal('.32'), Decimal('-.45')}, text
    assert numbers('r = − 4.5E−1; p=1e−3') == {Decimal('-.45'), Decimal('.001')}
    assert numbers('r = + 0.45; (0.32)') == {Decimal('.45'), Decimal('.32')}
    assert numbers('r = − − 0.45') == set()
    assert numbers('r = − + 0.45') == set()
    assert numbers('1e-3') == {Decimal('.001')}
    assert numbers('1e-') == set()


def test_exponents_are_whole_tokens_across_glyph_and_spacing_variants():
    from decimal import Decimal
    from itertools import product
    from review_numeric_evidence import numbers, MINUS_SIGNS, PLUS_SIGNS
    for mantissa, marker, sign, gap, inner, prefix, suffix in product(
            ['.45', '0.45', '4.5'], ['e', 'E'], MINUS_SIGNS + PLUS_SIGNS,
            ['', ' ', '\u00a0'], ['', ' ', '\n'], ['', 'r=', '('], ['', '%', ')', ';']):
        text = prefix + mantissa + marker + gap + sign + inner + '3' + suffix
        exponent = '-3' if sign in MINUS_SIGNS else '+3'
        assert numbers(text) == {Decimal(mantissa + 'e' + exponent)}, text
    for text in ['1e −3', '−4.5e −1', 'r1e −3', '1e −', '1e − −3',
                 '1e + -3', '1e-3.5', '1e-3e2', '1e -x3']:
        assert Decimal('-3') not in numbers(text), text
        assert Decimal('-1') not in numbers(text), text
    assert numbers('1e −3') == {Decimal('.001')}
    assert numbers('−4.5e −1') == {Decimal('-.45')}
    for text in ['r1e −3', '1e −', '1e − −3', '1e + -3', '1e-3.5', '1e-3e2', '1e -x3']:
        assert numbers(text) == set(), text


def test_range_decimal_and_punctuation_metamorphisms():
    from decimal import Decimal
    from itertools import product
    from review_numeric_evidence import numbers
    for a, b, dash in product(['0.32', '.32'], ['0.45', '.45'], ['-', '–', '—']):
        assert numbers(a + dash + b) == {Decimal('.32'), Decimal('.45')}
        assert numbers('−' + a + dash + '−' + b) == {Decimal('-.32'), Decimal('-.45')}
        for punctuation in [', ', '; ', ' ']:
            assert numbers(a + punctuation + '− ' + b) == {Decimal('.32'), Decimal('-.45')}
    assert numbers('n=1,234; 45%; p=.001; r=−.32.') == {
        Decimal(1234), Decimal(45), Decimal('.001'), Decimal('-.32')}


def test_scientific_damage_quarantines_entire_quote_not_just_first_match():
    from decimal import Decimal
    from review_numeric_evidence import numbers, scientific_text
    damaged = ['1e-3e-2', '1e -x-3', '1e-', '1e--3', '1e+-3', '1e-3.5',
               '1e -3 e -2', '1e -3 e x-2', '1e -3 4', '1xe-3', '1+e-3',
               '4.x5e-1', '4 .5e-1', '4. 5e-1']
    for token in damaged:
        quote = 'The value was ' + token + '; a separate count was 36.'
        assert scientific_text(quote)[1], token
        assert numbers(quote) == set(), token
    assert numbers('−4.5 e −1') == {Decimal('-.45')}
    assert numbers('36 English speakers and 3 examples') == {Decimal(36), Decimal(3)}
    assert numbers('36 e.g. participants') == {Decimal(36)}


def test_inserting_whitespace_or_operators_cannot_expose_scientific_fragments():
    from decimal import Decimal
    from review_numeric_evidence import numbers, scientific_text
    token = '4.5e-1'
    for gap in [' ', '\n', '\t', '\u00a0']:
        for position in range(len(token) + 1):
            mutated = token[:position] + gap + token[position:]
            assert numbers(mutated) <= {Decimal('.45')}, mutated
    from itertools import product
    for gaps in product(['', ' '], repeat=len(token) + 1):
        mutated = gaps[0] + ''.join(c + gap for c, gap in zip(token, gaps[1:]))
        assert numbers(mutated) <= {Decimal('.45')}, mutated
    # Internal insertions damage this token; they must not create a new number.
    for inserted in ['+', '-', '−', '/', '*', '^', 'e', 'E', 'x']:
        for position in range(1, len(token)):
            mutated = token[:position] + inserted + token[position:]
            assert scientific_text(mutated)[1], mutated
            assert numbers(mutated) == set(), mutated


def test_spaced_e_prefixed_words_cannot_hide_signed_numeric_fragments():
    from itertools import product
    from review_numeric_evidence import numbers, scientific_text, MINUS_SIGNS, PLUS_SIGNS
    for gap, word, before_sign, sign, inner, magnitude in product(
            [' ', '\t', '\n', '\u00a0'], ['ex', 'Ex', 'e_x', 'example', 'ex -x'], ['', ' ', '\n'],
            MINUS_SIGNS + PLUS_SIGNS, ['', ' ', '\n'], ['3', '.3']):
        quote = f'The coefficient was 1{gap}{word}{before_sign}{sign}{inner}{magnitude}; n=36.'
        assert scientific_text(quote)[1], quote
        assert numbers(quote) == set(), quote
    for text in ['36 English speakers', '3 examples', '36 e.g. participants']:
        assert not scientific_text(text)[1]


def test_long_e_prefixed_prose_does_not_require_combinatorial_backtracking():
    from review_numeric_evidence import scientific_text
    assert not scientific_text('3 e' + 'x' * 2000 + ' words')[1]
    assert scientific_text('3 e' + 'x' * 2000 + ' -3')[1]
    assert not scientific_text('3 e' + 'x ' * 1000 + 'words')[1]
    assert scientific_text('3 e' + 'x ' * 1000 + '-3')[1]


def test_whitespace_split_contaminated_exponents_are_quarantined_end_to_end():
    from review_numeric_evidence import numbers, scientific_text
    for token in ['1 ex x-3', '1 ex x -3', '1 ex x - .3', '1 ex a b -3', '1xe x-3', '1xe.5', '1xe', '1xe x.5', '1xe x 5']:
        assert scientific_text(token)[1], token
        assert numbers(token) == set(), token
    for quote in [
        'The reported association was 1 ex x-3 in the final model.',
        'The reported association was 1 ex x -3 in the final model.',
    ]:
        fm = {'findings': [{'id': 'f1', 'citation': '@Paper', 'statistics': {'r': '-3'}}]}
        row = dict(
            finding_id='f1', field='statistics.r', claim_number='-3',
            source_number='-3', matches=True, page=1, source_quote=quote,
        )
        problems = validate({'overall_verdict': 'approve', 'numeric_evidence': [row]}, fm, '=== PAGE 1 ===\n' + quote)
        assert problems and problems[0]['code'] == 'numeric_text_layer_damaged'
    for bad_claim in ['1xe', '1xe x.5']:
        fm = {'findings': [{'id': 'f1', 'citation': '@Paper', 'claim': bad_claim}]}
        problems = validate({'overall_verdict': 'approve', 'numeric_evidence': []}, fm, '=== PAGE 1 ===\nNo numbers here at all in the passage.')
        assert any(p['code'] == 'numeric_claim_malformed' and p['field'] == 'claim' for p in problems), bad_claim


def test_hyphenated_words_and_identifiers_keep_numeric_obligations():
    from decimal import Decimal
    from review_numeric_evidence import malformed_fields, numbers, scientific_text
    for text, expected in [
        ('the 3-week training period', {Decimal(3)}),
        ('3-week change was -3 points', {Decimal(3), Decimal(-3)}),
        ('1-syllable words compared to 3-syllable words', {Decimal(1), Decimal(3)}),
        ('In a 4-predictor model', {Decimal(4)}),
        ('in Val66Met carriers', set()),
        ('T1-weighted tissue concentration', set()),
        ('T1-weighted signal was -3', {Decimal(-3)}),
        ('LRSEx2/Ex1 was significantly higher', set()),
    ]:
        assert not scientific_text(text)[1], text
        assert numbers(text) == expected, text
        fm = {'findings': [{'id': 'f1', 'citation': '@Paper', 'claim': text}]}
        assert malformed_fields(fm) == [], text
        assert len(requirements(fm)) == len(expected), text


def test_malformed_claim_text_emits_explicit_problem_instead_of_dropping_checks():
    from review_numeric_evidence import malformed_fields
    claim = 'The association was 1e-3e-2 in 999 participants.'
    fm = {'findings': [{'id': 'f1', 'citation': '@Paper', 'claim': claim, 'sample': {'n': 36}}]}
    quote = 'In 36 participants, the secondary check was performed.'
    text = '=== PAGE 1 ===\n' + quote
    assert [r['field'] for r in malformed_fields(fm)] == ['claim']
    assert [(r['field'], r['claim_number']) for r in requirements(fm)] == [('sample.n', '36')]
    evidence = [dict(finding_id='f1', field='sample.n', claim_number='36', source_number='36',
                     matches=True, page=1, source_quote=quote)]
    problems = validate({'overall_verdict': 'approve', 'numeric_evidence': evidence}, fm, text)
    assert any(p['code'] == 'numeric_claim_malformed' and p['finding_id'] == 'f1' and p['field'] == 'claim'
               for p in problems)

    claim_only_fm = {'findings': [{'id': 'f1', 'citation': '@Paper', 'claim': claim}]}
    assert requirements(claim_only_fm) == []
    claim_only_problems = validate({'overall_verdict': 'approve', 'numeric_evidence': []}, claim_only_fm, text)
    assert any(p['code'] == 'numeric_claim_malformed' and p['field'] == 'claim' for p in claim_only_problems)

    bad_stat_fm = {'findings': [{'id': 'f1', 'citation': '@Paper', 'statistics': {'r': '--0.45'}}]}
    stat_problems = validate({'overall_verdict': 'approve', 'numeric_evidence': []}, bad_stat_fm, text)
    assert any(p['code'] == 'numeric_claim_malformed' and p['field'] == 'statistics.r' for p in stat_problems)

    for verdict in ('defer', 'reject'):
        assert validate({'overall_verdict': verdict, 'numeric_evidence': []}, fm, text) == []
