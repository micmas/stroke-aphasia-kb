"""Source-location and identity failures must survive model agreement."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from dysphagia_clinical import structural_findings

def finding(key='one',page=1,quote='The outcome was lower.',kind='primary_result'):
    return dict(analysis_key=key,evidence_type=kind,source_passages=[dict(page=page,quote=quote)])

def test_wrong_table_page_and_invented_prose_stay_held():
    rows=[finding('wrong_page',2),finding('invented',quote='Treatment cured all participants.')]
    issues=structural_findings(dict(findings=rows),['The outcome was lower.','A different analysis.'])
    assert all(issues.values())

def test_duplicate_analysis_and_cited_study_are_not_independent_evidence():
    rows=[finding(),finding(),finding('cited',kind='cited_study')]
    issues=structural_findings(dict(findings=rows),['The outcome was lower.'])
    assert any('duplicate' in x for x in issues['one'])
    assert any('Cited-study' in x for x in issues['cited'])

def test_layout_hyphenation_does_not_change_exact_source_identity():
    issues=structural_findings(dict(findings=[finding(quote='The out-come was lower.')]),['The outcome\nwas lower.'])
    assert issues['one']==[]
