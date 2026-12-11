import copy
import hashlib
import sys
from pathlib import Path
from unittest.mock import patch
import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import auto_review as AR
import review_blockers as B
from review_binding import review_digest


def entry():
    return {'id': 'age', 'created_by': 'agent:model:1', 'findings': [{
        'id': 'f1', 'strength': 'weak', 'evidence_quality': 'cohort',
        'provenance': {'confidence': 'high', 'flags': []},
        'source_passages': [{'page': 2, 'quote': 'A source quote', 'supports': 'claim'}]}]}


def classify(fm=None, **kwargs):
    checks = [AR.Check('schema_valid', True, True, []), AR.Check('pdf_quote_match', True, True, ['matched 1/1 quotes (100%) — exact 1'])]
    with patch.object(B, '_repair_phase_problem', return_value=None):
        return B.classify(fm or entry(), Path('/tmp/kb/drafts/predictors/age.md'), Path('/tmp/kb'), checks=kwargs.pop('checks', checks), **kwargs)


def test_only_current_completed_checks_are_ready():
    assert classify()['state'] == 'ready_0'
    fm = entry(); fm['findings'][0]['provenance']['flags'] = ['not_transcribed:statistics']
    out = classify(fm)
    assert out['state'] == 'hold_infra' and not out['verified']
    assert classify(checks=[])['state'] == 'hold_infra'


def test_agent_hold_is_human_and_older_agent_marks_do_not_approve():
    fm = entry(); fm['created_by'] = 'agent:source-repair/round3'
    fm['findings'][0]['provenance']['flags'] = ['agent_source_repair_pending_human_review']
    fm['reviewer_marks'] = [{'id': 'source-repair-round2', 'by': 'agent:source-repair', 'status': 'done'}]
    before = copy.deepcopy(fm)
    out = classify(fm)
    assert out['state'] == 'focused_1'
    assert out['blockers'][0]['code'] == 'agent_authored'
    assert fm == before
    assert not B.is_auto_prep_flag('agent_source_repair_pending_human_review')
    from repair_for_auto_review import repairable
    assert not repairable('agent_source_repair_pending_human_review')


def test_unmapped_reasons_and_failed_consistency_stay_out_of_focused_lane():
    with patch.object(AR, 'classify_tier', return_value=('B', ['new unknown rule'])):
        assert classify()['state'] == 'multi'
    checks = [AR.Check('schema_valid', True, True, []), AR.Check('pdf_quote_match', True, True, ['matched 1/1']), AR.Check('cross_finding_consistency', False, False, ['conflict'])]
    assert classify(checks=checks)['state'] == 'multi'


def test_incomplete_defer_is_infrastructure_not_scientific_concern():
    run = {'draft_sha256': 'current', 'llm_review': {'independent': True, 'model': 'reviewer:1', 'vote_reviews': [{'parsed': {'overall_verdict': 'defer'}, 'problems': ['response truncated']}]}}
    out = classify(report={'runs': [run]}, draft_sha256='current')
    assert out['state'] == 'hold_infra'
    assert classify(report={'runs': [run]}, draft_sha256='changed')['state'] == 'hold_infra'


def test_two_distinct_scientific_concerns_are_not_one_blocker():
    run = {'draft_sha256': 'current', 'llm_review': {'independent': True, 'model': 'reviewer:1', 'vote_reviews': [{'parsed': {'overall_verdict': 'defer', 'per_finding': [{'numbers_match': False, 'limitations_captured': False, 'concern': 'Check table and caveat'}]}}]}}
    out = classify(report={'runs': [run]}, draft_sha256='current')
    assert out['state'] == 'multi'
    assert len(out['blockers']) == 2


def test_ack_requires_exact_current_blocker_explicit_confirmation_and_note():
    fm = entry(); fm['created_by'] = 'agent:source-repair'
    triage = classify(fm)
    good = {'fingerprint': triage['blockers'][0]['fingerprint'], 'code': 'agent_authored', 'confirmed': True, 'note': 'Checked page 2.'}
    assert B.acknowledgement_problem(triage, good) is None
    for ack in (None, {}, {**good, 'code': 'other'}, {**good, 'confirmed': False}, {**good, 'note': ' '}):
        assert B.acknowledgement_problem(triage, ack)
    assert B.acknowledgement_problem(classify(), good) is None


def test_stored_pdf_checks_are_never_reused_for_changed_source(tmp_path):
    draft = tmp_path / 'drafts/predictors/age.md'; draft.parent.mkdir(parents=True)
    draft.write_text('---\n' + yaml.safe_dump(entry()) + '---\n')
    report = {'runs': [{'draft_sha256': hashlib.sha256(draft.read_bytes()).hexdigest(), 'checks': [{'name': 'pdf_quote_match', 'passed': True, 'details': ['matched 1/1']}]}]}
    with patch.object(B, '_load_report', return_value=report), patch.object(AR, 'check_pdf_quote_match', return_value=AR.Check('pdf_quote_match', False, True, ['absent'])) as pdf, patch.object(AR, 'screening_block', return_value=None):
        out = B.classify_draft_file(draft, tmp_path)
    pdf.assert_called_once()
    assert any(b['code'] == 'quote_absent' for b in out['blockers'])


@pytest.mark.parametrize('operation', ['comment', 'opinion', 'resolve'])
def test_review_metadata_does_not_hide_matching_model_concern(tmp_path, operation):
    import portal_import as PI
    from review_binding import finding_ids
    fm = entry(); fm['reviewer_marks'] = [{'id': 'm1', 'by': 'human:test', 'status': 'pending', 'note': 'Check table'}]
    draft = tmp_path / 'drafts/predictors/age.md'; draft.parent.mkdir(parents=True)
    original = '---\n' + yaml.safe_dump(fm) + '---\n'; draft.write_text(original)
    report = {'runs': [{'draft_sha256': hashlib.sha256(original.encode()).hexdigest(), 'llm_review': {'independent': True, 'model': 'reviewer:1', 'vote_reviews': [{'parsed': {'overall_verdict': 'defer', 'rationale': 'Check numbers', 'per_finding': [{'numbers_match': False}]}}]}}]}
    rec = {'id': 'drafts/predictors/age.md', 'draft_digest': review_digest(fm), 'finding_ids': finding_ids(fm)}
    with patch.object(PI, 'ROOT', tmp_path), patch.object(B, '_load_report', return_value=report), patch.object(AR, 'check_pdf_quote_match', return_value=AR.Check('pdf_quote_match', True, True, ['matched 1/1'])), patch.object(AR, 'screening_block', return_value=None):
        if operation == 'comment':
            PI.apply_comment({**rec, 'text': 'Check the source'}, 'test-reviewer', True, {})
        elif operation == 'opinion':
            PI.apply_verdict({**rec, 'verdict': 'agree_defer'}, 'test-reviewer', True, True, False, {})
        else:
            PI.apply_resolution({**rec, 'resolutions': [{'id': 'm1', 'confirmed': True, 'note': 'Checked table'}]}, 'test-reviewer', True, True, {})
        out = B.classify_draft_file(draft, tmp_path)
        assert any(b['code'] == 'model_concern' for b in out['blockers'])
        # Scientific edits break the lineage, even with an unchanged report sidecar.
        changed, body = PI.parse_markdown(draft); changed['findings'][0]['claim'] = 'A different claim'
        PI._write(draft, changed, body)
        out = B.classify_draft_file(draft, tmp_path)
        assert out['state'] == 'hold_infra'
        assert 'model_review_stale' in out['auto_remaining']


def test_import_recomputes_blocker_before_calling_promotion(tmp_path):
    import portal_import as PI
    from review_binding import finding_ids
    from test_schema_v28 import ENTRY
    fm = copy.deepcopy(ENTRY); fm['created_by'] = 'agent:source-repair'
    fm['findings'][0]['relationship'] = 'correlational'
    draft = tmp_path / 'drafts/predictors/age.md'; draft.parent.mkdir(parents=True)
    draft.write_text('---\n' + yaml.safe_dump(fm) + '---\n')
    rec = {'id': 'drafts/predictors/age.md', 'verdict': 'approve', 'draft_digest': review_digest(fm), 'finding_ids': finding_ids(fm), 'per_finding': [{'id': 'f1', 'verdict': 'agree'}]}
    pdf = AR.Check('pdf_quote_match', True, True, ['matched 1/1'])
    with patch.object(PI, 'ROOT', tmp_path), patch.object(AR, 'check_pdf_quote_match', return_value=pdf), patch.object(AR, 'screening_block', return_value=None), patch.object(AR, 'apply_manual_verdict', return_value=(AR.Verdict.APPROVE, [])) as promote:
        assert PI.apply_verdict(rec, 'test-reviewer', True, False, True, {}).status == 'blocked'
        promote.assert_not_called()
        rec['blocker_ack'] = {'fingerprint': B.classify_draft_file(draft, tmp_path)['blockers'][0]['fingerprint'], 'code': 'agent_authored', 'confirmed': True, 'note': 'Checked the source page.'}
        assert PI.apply_verdict(rec, 'test-reviewer', True, True, True, {}).status == 'applied'
        promote.assert_called_once()
        saved, _ = PI.parse_markdown(draft)
        assert saved['portal_reviews'][-1]['blocker_digest'] == review_digest(saved)


def test_promotion_rechecks_ack_and_retains_resolution(tmp_path):
    import promote as P
    from types import SimpleNamespace
    from test_schema_v28 import ENTRY
    fm = copy.deepcopy(ENTRY); fm['created_by'] = 'agent:source-repair'
    fm['findings'][0]['relationship'] = 'correlational'
    draft = tmp_path / 'drafts/predictors/age.md'; draft.parent.mkdir(parents=True)
    args = SimpleNamespace(approve=str(draft), reviewer='human:test-reviewer', tier='B', extractor=None)
    pdf = AR.Check('pdf_quote_match', True, True, ['matched 1/1'])
    def write():
        draft.write_text('---\n' + yaml.safe_dump(fm) + '---\n')
    write()
    with patch.object(P, 'ROOT', tmp_path), patch.object(P, 'LOG', tmp_path / 'audit.md'), patch.object(AR, 'check_pdf_quote_match', return_value=pdf), patch.object(AR, 'screening_block', return_value=None):
        with pytest.raises(ValueError, match='Confirm'):
            P.cmd_approve(args)
        ack = {'fingerprint': B.classify_draft_file(draft, tmp_path)['blockers'][0]['fingerprint'], 'code': 'agent_authored', 'confirmed': True, 'note': 'Checked source page 3, caveats retained.'}
        fm['portal_reviews'] = [{'by': args.reviewer, 'verdict': 'approve', 'blocker_digest': review_digest(fm), 'blocker_ack': {**ack, 'surplus_source_note': 'Must not enter canonical review metadata'}}]
        write(); P.cmd_approve(args)
        canonical = next((tmp_path / 'predictors').glob('*.md'))
        approved, _ = AR.parse_markdown(canonical)
        assert approved['findings'][0]['review']['blocker_resolution'] == ack
        issues = []; AR._validate_v2_entry(approved, str(canonical), issues)
        assert not issues
        assert not draft.exists()


def test_independent_pending_marks_are_multiple_real_obligations():
    fm = entry(); fm['reviewer_marks'] = [{'id': 'a', 'by': 'human:test'}, {'id': 'b', 'by': 'human:test'}]
    out = classify(fm)
    assert out['state'] == 'multi'
    assert len(out['blockers']) == 2


def test_approve_label_cannot_hide_failed_scientific_check():
    run = {'draft_sha256': 'current', 'llm_review': {'independent': True, 'model': 'reviewer:1', 'vote_reviews': [{'parsed': {'overall_verdict': 'approve', 'per_finding': [{'numbers_match': False}]}}]}}
    assert classify(report={'runs': [run]}, draft_sha256='current')['state'] == 'focused_1'


def test_completed_approvals_ignore_positive_free_text_and_empty_defers_block():
    run = {'draft_sha256':'current', 'llm_review': {'independent': True, 'model':'reviewer:1', 'vote_reviews': [{'parsed': {'overall_verdict':'approve', 'rationale':'All supported', 'per_finding':[{'omissions':'None material', 'concern':'None material'}]}}]}}
    report = {'runs':[run, {'draft_sha256':'current', 'mode':'deterministic'}]}
    assert classify(report=report,draft_sha256='current')['state'] == 'ready_0'
    run['llm_review']['vote_reviews'][0]['parsed'] = {'overall_verdict':'defer'}
    assert classify(report=report,draft_sha256='current')['state'] == 'focused_1'


@pytest.mark.parametrize('extra', [{'independent':False}, {'guardrails':['no paper text available']}, {'guardrails':['discarded a pass: invalid output']}])
def test_ineligible_model_readings_remain_infrastructure_holds(extra):
    run={'draft_sha256':'current','llm_review':{'vote_reviews':[{'parsed':{'overall_verdict':'approve'}}],**extra}}
    assert classify(report={'runs':[run]},draft_sha256='current')['state'] == 'hold_infra'


def test_phase_check_failure_is_not_silently_ready():
    with patch.object(B, '_repair_phase_problem', side_effect=ImportError('missing phase module')):
        checks=[AR.Check('schema_valid',True,True,[]),AR.Check('pdf_quote_match',True,True,['matched 1/1'])]
        out=B.classify(entry(),Path('/tmp/kb/drafts/predictors/age.md'),Path('/tmp/kb'),checks=checks)
    assert out['state']=='hold_infra'
    assert 'phase_check_failed' in out['auto_remaining']


def test_resolve_then_verdict_keeps_surplus_ack_as_note(tmp_path):
    import portal_import as PI
    from review_binding import finding_ids
    from test_schema_v28 import ENTRY
    fm=copy.deepcopy(ENTRY);fm['created_by']='agent:mapper:1';fm['findings'][0]['provenance']['extracted_by']='agent:mapper:1';fm['findings'][0]['relationship']='correlational'
    fm['reviewer_marks']=[{'id':'m1','by':'human:test-reviewer','status':'pending','note':'Check sample'}]
    draft=tmp_path/'drafts/predictors/sample.md';draft.parent.mkdir(parents=True)
    draft.write_text('---\n'+yaml.safe_dump(fm)+'---\n')
    rec={'id':'drafts/predictors/sample.md','draft_digest':review_digest(fm),'finding_ids':finding_ids(fm),'reviewer':'test@example.test','portal':'local'}
    pdf=AR.Check('pdf_quote_match',True,True,['matched 1/1'])
    with patch.object(PI,'ROOT',tmp_path),patch.object(AR,'check_pdf_quote_match',return_value=pdf),patch.object(AR,'screening_block',return_value=None),patch.object(AR,'apply_manual_verdict',return_value=(AR.Verdict.APPROVE,[])) as promote:
        assert PI.apply_resolution({**rec,'resolutions':[{'id':'m1','confirmed':True,'note':'Verified sample page 3'}]},'test-reviewer',True,True,{}).status=='applied'
        result=PI.apply_verdict({**rec,'verdict':'approve','per_finding':[{'id':'f1','verdict':'agree'}],'blocker_ack':{'code':'unresolved_mark:m1','confirmed':True,'note':'Verified sample page 3'}},'test-reviewer',True,True,True,{})
        assert result.status=='applied'
        promote.assert_called_once()
        saved,_=PI.parse_markdown(draft)
        assert saved['portal_reviews'][-1]['portal']=='local'
        assert 'surplus_source_note' in saved['portal_reviews'][-1]
        assert 'blocker_ack' not in saved['portal_reviews'][-1]


def test_clean_dry_run_repair_never_projects_materialized_readiness():
    fm=entry();fm['findings'][0]['provenance'].update(confidence='low',flags=['core_text_check_only'])
    out=classify(fm,repair_audit={'problems':[],'response':{'decision':'ready'}})
    assert out['state']=='hold_infra' and not out['verified']


def test_unreadable_model_report_is_unresolved_provenance(tmp_path):
    report=tmp_path/'logs/auto_review/predictors/age.yaml';report.parent.mkdir(parents=True)
    report.write_text('runs: [broken')
    loaded=B._load_report(tmp_path,'predictors',Path('age.md'))
    out=classify(report=loaded,draft_sha256='current')
    assert out['state']=='hold_infra'
    assert 'model_review_stale' in out['auto_remaining']


@pytest.mark.parametrize('code,detail', [
    ('numeric_evidence_missing','numeric source evidence missing'),
    ('numeric_evidence_invalid','claimed number differs from source'),
    ('numeric_evidence_invalid','numeric source quote not found on its cited page'),
    ('numeric_evidence_invalid','not every number was checked'),
])
def test_numeric_only_failed_approvals_never_look_ready_or_agree(code,detail):
    vote={'parsed':{'overall_verdict':'approve'},'problems':[detail],
          'numeric_problems':[{'code':code,'detail':detail}],'incomplete':False}
    run={'draft_sha256':'current','llm_review':{'model':'reviewer:1','independent':True,'vote_reviews':[copy.deepcopy(vote) for _ in range(3)]}}
    out=classify(report={'runs':[run]},draft_sha256='current')
    assert out['state']=='hold_infra' and not out['verified']
    assert out['model_opinion']['agree']==0
    assert any(b['code']==code and detail in b['detail'] for b in out['blockers'])


def test_preflight_hold_does_not_erase_prior_current_scientific_concern():
    prior={'draft_sha256':'current','llm_review':{'independent':True,'model':'reviewer:1','vote_reviews':[{'parsed':{'overall_verdict':'defer','rationale':'Check selected outcome','per_finding':[{'numbers_match':False}]}}]}}
    hold={'draft_sha256':'current','llm_review':{'preflight_hold':True}}
    out=classify(report={'runs':[prior,hold]},draft_sha256='current')
    assert out['state']=='focused_1' and out['blockers'][0]['code']=='model_concern'
    assert classify(report={'runs':[hold]},draft_sha256='current')['state']=='hold_infra'


def test_successful_non_thinking_fallback_is_not_a_validated_vote():
    run={'draft_sha256':'current','llm_review':{'independent':True,'model':'reviewer:1','vote_reviews':[{'parsed':{'overall_verdict':'approve'},'thinking_fallback':'thinking budget exhausted'}]}}
    out=classify(report={'runs':[run]},draft_sha256='current')
    assert out['state']=='hold_infra' and not out['verified']
    assert out['model_opinion']['agree']==0
    assert 'uncalibrated' in out['model_opinion']['summary']


def test_malformed_current_report_payload_is_held_not_ready():
    run={'draft_sha256':'current','llm_review':'malformed payload'}
    out=classify(report={'runs':[run]},draft_sha256='current')
    assert out['state']=='hold_infra' and not out['verified']


@pytest.mark.parametrize('fragment', [
    '− 0.45', 'r−0.45', '(− 0.45)', '−4.5e-1', '– 0.45',
    '— 0.45', '‑ 0.45', '− − 0.45', '− + 0.45',
])
def test_source_sign_validation_reaches_classifier(fragment):
    from review_numeric_evidence import validate
    quote = f'The reported correlations were r = 0.32, {fragment} in the adjusted model.'
    fm = entry(); fm['findings'][0]['statistics'] = {'r': '.45'}
    parsed = {'overall_verdict': 'approve', 'numeric_evidence': [dict(
        finding_id='f1', field='statistics.r', claim_number='.45', source_number='.45',
        matches=True, page=1, source_quote=quote)]}
    problems = validate(parsed, fm, '=== PAGE 1 ===\n' + quote)
    assert problems
    vote = {'parsed': parsed, 'numeric_problems': problems,
            'problems': [p['detail'] for p in problems], 'incomplete': False}
    run = {'draft_sha256': 'current', 'llm_review': {
        'independent': True, 'model': 'reviewer:1', 'vote_reviews': [vote]}}
    out = classify(fm, report={'runs': [run]}, draft_sha256='current')
    assert out['state'] == 'hold_infra' and not out['verified']
    assert out['model_opinion']['agree'] == 0
    assert any(b['code'].startswith('numeric_') for b in out['blockers'])


@pytest.mark.parametrize('claimed', ['.45', '-.45'])
@pytest.mark.parametrize('pair', ['0.32 – 0.45', '.32 – .45', '0.32 – .45', '.32 – 0.45', '−.32 – −.45'])
def test_ambiguous_decimal_range_requires_explicit_source_check(claimed, pair):
    from review_numeric_evidence import validate
    quote = f'The reported correlations were {pair} in the adjusted model.'
    fm = entry(); fm['findings'][0]['statistics'] = {'r': claimed}
    parsed = {'overall_verdict': 'approve', 'numeric_evidence': [dict(
        finding_id='f1', field='statistics.r', claim_number=claimed, source_number=claimed,
        matches=True, page=1, source_quote=quote)]}
    problems = validate(parsed, fm, '=== PAGE 1 ===\n' + quote)
    assert problems[0]['code'] == 'numeric_text_layer_damaged'
    vote = {'parsed': parsed, 'numeric_problems': problems, 'problems': [p['detail'] for p in problems]}
    run = {'draft_sha256': 'current', 'llm_review': {
        'independent': True, 'model': 'reviewer:1', 'vote_reviews': [vote]}}
    out = classify(fm, report={'runs': [run]}, draft_sha256='current')
    assert out['state'] == 'focused_1'
    assert out['blockers'][0]['code'] == 'numeric_text_layer_damaged'
    assert out['model_opinion']['agree'] == 0


@pytest.mark.parametrize('token,claimed', [
    ('1e −3', '-3'), ('−4.5e −1', '-1'), ('1E - 3', '-3'),
    ('1e − −3', '-3'), ('1e-3.5', '-3.5'), ('r1e −3', '-3'),
])
def test_exponent_fragments_never_reach_verified_agreement(token, claimed):
    from review_numeric_evidence import validate
    quote = f'The adjusted regression coefficient was {token} in the final model.'
    fm = entry(); fm['findings'][0]['statistics'] = {'coefficient': claimed}
    parsed = {'overall_verdict': 'approve', 'numeric_evidence': [dict(
        finding_id='f1', field='statistics.coefficient', claim_number=claimed,
        source_number=claimed, matches=True, page=1, source_quote=quote)]}
    problems = validate(parsed, fm, '=== PAGE 1 ===\n' + quote)
    assert problems
    vote = {'parsed': parsed, 'numeric_problems': problems, 'problems': [p['detail'] for p in problems]}
    run = {'draft_sha256': 'current', 'llm_review': {
        'independent': True, 'model': 'reviewer:1', 'vote_reviews': [vote]}}
    out = classify(fm, report={'runs': [run]}, draft_sha256='current')
    assert out['state'] != 'ready_0'
    assert out['model_opinion']['agree'] == 0


def test_malformed_claim_numeric_text_never_reaches_ready_or_agreement():
    from review_numeric_evidence import validate
    quote = 'In 36 participants, the secondary check was performed.'
    fm = entry()
    fm['findings'][0]['claim'] = 'The association was 1e-3e-2 in 999 participants.'
    fm['findings'][0]['sample'] = {'n': 36}
    parsed = {'overall_verdict': 'approve', 'numeric_evidence': [dict(
        finding_id='f1', field='sample.n', claim_number='36', source_number='36',
        matches=True, page=1, source_quote=quote)]}
    problems = validate(parsed, fm, '=== PAGE 1 ===\n' + quote)
    assert any(p['code'] == 'numeric_claim_malformed' for p in problems)
    vote = {'parsed': parsed, 'numeric_problems': problems, 'problems': [p['detail'] for p in problems]}
    run = {'draft_sha256': 'current', 'llm_review': {
        'independent': True, 'model': 'reviewer:1', 'vote_reviews': [vote]}}
    out = classify(fm, report={'runs': [run]}, draft_sha256='current')
    assert out['state'] == 'hold_infra' and not out['verified']
    assert out['model_opinion']['agree'] == 0
    assert any(b['code'] == 'numeric_claim_malformed' for b in out['blockers'])


@pytest.mark.parametrize('token,claimed', [
    ('1e-3e-2', '-2'), ('1e -x-3', '-3'), ('−4.5 e −1', '-1'),
    ('1e-', '36'), ('1e--3', '36'), ('1e-3 e-2', '36'), ('4.x5e-1', '4'),
    ('1 ex-3', '-3'), ('1 ex-3', '36'), ('1 ex + .3', '.3'),
    ('1 Ex − 3', '-3'), ('1 e_x-3', '-3'),
    ('1 ex x-3', '-3'), ('1 ex x -3', '-3'),
])
def test_scientific_damage_is_a_whole_evidence_hold(token, claimed):
    from review_numeric_evidence import validate
    quote = f'The coefficient was {token}; a separate sample count was 36 participants.'
    fm = entry(); fm['findings'][0]['statistics'] = {'coefficient': claimed}
    parsed = {'overall_verdict': 'approve', 'numeric_evidence': [dict(
        finding_id='f1', field='statistics.coefficient', claim_number=claimed,
        source_number=claimed, matches=True, page=1, source_quote=quote)]}
    problems = validate(parsed, fm, '=== PAGE 1 ===\n' + quote)
    assert problems
    vote = {'parsed': parsed, 'numeric_problems': problems, 'problems': [p['detail'] for p in problems]}
    run = {'draft_sha256': 'current', 'llm_review': {
        'independent': True, 'model': 'reviewer:1', 'vote_reviews': [vote]}}
    out = classify(fm, report={'runs': [run]}, draft_sha256='current')
    assert out['state'] != 'ready_0'
    assert out['model_opinion']['agree'] == 0


def test_malformed_claim_numeric_text_never_reaches_ready_or_agreement():
    from review_numeric_evidence import validate
    quote = 'In 36 participants, the secondary check was performed.'
    fm = entry()
    fm['findings'][0]['claim'] = 'The association was 1e-3e-2 in 999 participants.'
    fm['findings'][0]['sample'] = {'n': 36}
    parsed = {'overall_verdict': 'approve', 'numeric_evidence': [dict(
        finding_id='f1', field='sample.n', claim_number='36', source_number='36',
        matches=True, page=1, source_quote=quote)]}
    problems = validate(parsed, fm, '=== PAGE 1 ===\n' + quote)
    assert any(p['code'] == 'numeric_claim_malformed' for p in problems)
    vote = {'parsed': parsed, 'numeric_problems': problems, 'problems': [p['detail'] for p in problems]}
    run = {'draft_sha256': 'current', 'llm_review': {
        'independent': True, 'model': 'reviewer:1', 'vote_reviews': [vote]}}
    out = classify(fm, report={'runs': [run]}, draft_sha256='current')
    assert out['state'] == 'hold_infra' and not out['verified']
    assert out['model_opinion']['agree'] == 0
    assert any(b['code'] == 'numeric_claim_malformed' for b in out['blockers'])
