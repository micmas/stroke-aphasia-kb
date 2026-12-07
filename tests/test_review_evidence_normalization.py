import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from review_evidence_normalization import normalize_item


def item(quote,value='15'):
    return dict(source_quote=quote,source_number=value,claim_number=value,matches=True,page=5,field='claim')


def test_expand_only_reviewed_same_page_passage():
    short='Patients scored lower on several memory measures.'
    full=short+' These included the 15-min Delay task.'
    evidence=item(short)
    passage=dict(quote=full,page=5,supports='claim')
    result=normalize_item(evidence,full,[passage])
    assert result['source_quote']==full
    assert result['original_source_quote']==short
    assert normalize_item(evidence,full,[])==evidence
    assert normalize_item(evidence,full,[dict(passage,page=6)])==evidence
    assert normalize_item(item(short,'3600'),full,[passage])==item(short,'3600')


def test_duplicate_prefix_only():
    source='There was no significant difference between groups (OR = 1.07, P = 0.40, Fig 3).'
    evidence=item('P = 0.40, Fig 3). '+source,'1.07')
    assert normalize_item(evidence,source)['source_quote']==source
    fabricated=item('There was a large treatment effect, OR = 1.07.','1.07')
    assert normalize_item(fabricated,source)==fabricated
    negation=item('NOT '+source,'1.07')
    assert normalize_item(negation,source)==negation


def test_restores_pdf_numeric_range_linebreak_without_changing_value():
    quote='The pooled estimate was 1.83 with confidence interval 1.47–2.28.'
    source=quote.replace('1.47–2.28','1.47–\n2.28')
    fixed=normalize_item(item(quote,'1.83'),source)
    assert fixed['source_quote']==source
    assert fixed['original_source_quote']==quote
    assert normalize_item(item(quote,'1.83'),source.replace('1.83','1.84'))==item(quote,'1.83')
