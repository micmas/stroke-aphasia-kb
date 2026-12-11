"""Regression fixtures for the December human audit and independent portal recheck."""
import copy
import json
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import pytest
import review_identity as identity
import review_numeric_evidence as numeric
import source_routing as routing
import auto_review as ar


def test_lineage_includes_every_content_role_and_never_resolves_unknown_agent():
    fm = dict(created_by='agent:relationship-converter', findings=[dict(
        provenance=dict(extracted_by='model:mapper:1', source_repaired_by='model:repair:1'),
        edits=[dict(by='model:editor:1')])], relationship_review=dict(
        original_attempt=dict(binding=dict(model='original:1')),
        source_check=dict(publication_correction=dict(by='agent:source-repair'))))
    for reviewer in ['mapper:1', 'repair:1', 'editor:1', 'original:1', 'other:1']:
        assert not identity.independence(fm, reviewer)[0]
    del fm['relationship_review']['source_check']
    assert identity.independence(fm, 'other:1')[0]
    fm['findings'].append({})
    assert not identity.independence(fm, 'other:1')[0]


def test_damaged_bhogal_text_keeps_unknown_statistic_sign_held():
    quote = 'The correlation was reported as (r0.948, P0.0001, n9) in the analysis.'
    fm = {'findings':[dict(id='f1', citation='@Bhogal2003', sample={'n':9}, statistics={'r':'-0.948','threshold':'0.0001'})]}
    evidence=[dict(**r, source_number=r['claim_number'], matches=True, page=2, source_quote=quote) for r in numeric.requirements(fm)]
    problems=numeric.validate(dict(overall_verdict='approve', numeric_evidence=evidence), fm, '=== PAGE 2 ===\n'+quote)
    assert len(problems)==1
    assert problems[0]['code']=='numeric_text_layer_damaged'
    assert problems[0]['field']=='statistics.r' and problems[0]['page']==2
    assert all(item.get('text_layer_note') for item in evidence if item['field'] != 'statistics.r')
    assert not numeric.glyph_number('r0.948', Decimal('0.948'), 'statistics.r')
    assert numeric.numbers('1 - 7') == {Decimal(1), Decimal(7)}
    assert numeric.numbers('–0.34') == {Decimal('-0.34')}


@pytest.mark.parametrize('identifier', ['age','age_at_stroke','sex','gender','time_since_stroke','time_post_onset','education','handedness','stroke_severity','initial_aphasia_severity','total_lesion','lesion_volume','total_lesion_volume','lesion_size_non_language_activation'])
def test_demographic_and_global_metrics_never_become_regions(identifier):
    card=dict(kind='classical', bucket='regions', entity_id=identifier, target_kind='impairment', method='LSM')
    assert 'route_conflict:global_predictor' in routing.route_conflicts(card)


def test_human_audit_routing_errors():
    # Alyahya behavioural regions; Benghanem combined ART + MRI model.
    assert routing.route_conflicts(dict(kind='classical', method='behavioral_only', target_kind='impairment'))
    assert routing.route_conflicts(dict(kind='predictor', method='behavioral_only', predictor_type='imaging_metric'))
    assert routing.route_conflicts(dict(kind='classical', method='LSM', target_kind='region'))
    assert routing.route_conflicts(dict(kind='classical', method='LSM', target_kind='impairment'), 'non_imaging')


def test_canonical_anchor_collision_and_outcome_suffix_are_holds():
    catalog={'brocas_area':dict(name="Broca's area",aliases=['Broca']), 'left_ifg':dict(name='Left IFG',aliases=['Broca'])}
    card=dict(bucket='regions', entity_id='brocas_area_executive_function', name='Broca executive function', region_anchor='brocas_area')
    assert routing.anchor_region(card,catalog)==['outcome_specific_region_slug']
    card.update(entity_id='broca',name='Broca')
    assert routing.anchor_region(card,catalog)==['region_anchor_ambiguous']
    card.update(entity_id='left_ifg',name='Left IFG')
    assert routing.anchor_region(card,catalog)==[] and card['region_anchor']=='left_ifg'
    card.update(entity_id='new_label',name='New label',region_anchor='brocas_area')
    assert routing.anchor_region(card,catalog)==['region_anchor_model_selected:brocas_area']


def test_thinking_fallback_keeps_prompt_seed_and_records_incomplete(monkeypatch):
    import ollama_client as client
    import model_config
    monkeypatch.setattr(model_config, 'review_profile', lambda *a: dict(think=True,think_budget=2,answer_budget=50))
    calls=[]
    def chat(prompt, **kwargs):
        calls.append((prompt, kwargs))
        if len(calls)==1: raise client.ThinkingBudgetExceeded('budget exhausted')
        return dict(text='{}', truncated_output=True)
    monkeypatch.setattr(client,'chat',chat)
    result=ar._one_llm_pass('same paper','reviewer:1','http://localhost:11434',['f1'],0,123)
    assert result['incomplete'] and result['thinking_fallback']=='budget exhausted'
    assert calls[0][0]==calls[1][0]
    assert calls[0][1]['seed']==calls[1][1]['seed']==123
    assert calls[1][1]['think'] is False and calls[1][1]['max_tokens']==50


def test_stream_budget_closes_response(monkeypatch):
    import ollama_client as client
    closed=[]
    class Stream:
        def __enter__(self):return self
        def __exit__(self,*a):closed.append(True)
        def __iter__(self):
            yield json.dumps({'message':{'thinking':'x'*100}, 'done':False}).encode()
    monkeypatch.setattr(client,'model_capabilities',lambda *a:{'thinking'})
    monkeypatch.setattr(client.urllib.request,'urlopen',lambda *a,**k:Stream())
    with pytest.raises(client.ThinkingBudgetExceeded):
        client.chat('paper',model='reviewer:1',think=True,max_think_tokens=2,verbose=False)
    assert closed==[True]


def test_structured_caveats_cannot_disappear_or_change():
    from repair_for_auto_review import caveat_problems
    old=dict(author_limitations=['Small sample'], contradictions=[{'finding':'f1','note':'Conflicting result'}],
             confounders_not_controlled={'age':{'controlled':False}}, notes='n=39, sex totals 38')
    assert not caveat_problems(old,copy.deepcopy(old))
    for field in old:
        fixed=copy.deepcopy(old);fixed.pop(field)
        assert any(field in p for p in caveat_problems(old,fixed))
    fixed=copy.deepcopy(old);fixed['confounders_not_controlled']['age']['controlled']=True
    assert caveat_problems(old,fixed)


def test_public_review_excludes_private_audit_payload():
    from export_webapp import public_review
    review=dict(reviewer='human:reviewer',reviewed_on='2026-12-11',tier='B',source_checks=[{'quote':'restricted text','resolution_record':'email-name.json'}],blocker_resolution={'note':'private source note'})
    assert public_review(review)=={key:review[key] for key in ('reviewer','reviewed_on','tier')}


def test_same_code_changed_blocker_requires_new_ack():
    from review_blockers import acknowledgement_problem,blocker_fingerprint
    blocker=dict(code='model_concern', detail='Check denominator', page=2, quote='First passage')
    blocker['fingerprint']=blocker_fingerprint(blocker,{'model':'reviewer:1'})
    triage=dict(state='focused_1',verified=True,blockers=[blocker])
    ack=dict(code=blocker['code'],fingerprint=blocker['fingerprint'],confirmed=True,note='Checked PDF')
    assert acknowledgement_problem(triage,ack) is None
    for key,value in [('detail','Check timing'),('page',3),('quote','Other passage')]:
        changed={**blocker,key:value};changed['fingerprint']=blocker_fingerprint(changed,{'model':'reviewer:1'})
        assert acknowledgement_problem({**triage,'blockers':[changed]},ack)


def test_paused_model_transaction_allows_unrelated_human_write_but_blocks_overlap(tmp_path):
    import promotion_transaction as tx
    pending=tmp_path/'logs/promotion_transactions/pending.json';pending.parent.mkdir(parents=True)
    source=tmp_path/'drafts/predictors/a.md';source.parent.mkdir(parents=True);source.write_text('draft A')
    pending.write_text(json.dumps(dict(done=False,draft='drafts/predictors/a.md',canonical='predictors/a.md',line='MODEL-APPROVED | reviewer: model:m:1')))
    before=pending.read_bytes()
    other=tmp_path/'drafts/predictors/b.md';other.write_text('draft B')
    assert not tx.recover_pending(tmp_path,other)
    tx.commit(tmp_path,other,tmp_path/'predictors/b.md','human approved',tmp_path/'logs/audit.md','APPROVED | reviewer: human:test')
    assert pending.read_bytes()==before and source.exists()
    assert (tmp_path/'predictors/b.md').read_text()=='human approved'
    with pytest.raises(ValueError,match='paused'):
        tx.recover_pending(tmp_path,source)
    other.write_text('different draft for A')
    with pytest.raises(ValueError,match='Overlapping'):
        tx.commit(tmp_path,other,tmp_path/'predictors/a.md','replacement',tmp_path/'logs/audit.md','APPROVED')
    assert not (tmp_path/'predictors/a.md').exists()


def test_corrupt_lineage_holds_import_without_mutating_draft(tmp_path,monkeypatch):
    import review_lineage as lineage
    import portal_import as portal
    from review_binding import review_digest, finding_ids
    from test_schema_v28 import ENTRY
    import yaml
    fm=copy.deepcopy(ENTRY)
    draft=tmp_path/'drafts/predictors/a.md';draft.parent.mkdir(parents=True)
    draft.write_text('---\n'+yaml.safe_dump(fm)+'---\n')
    log=lineage.lineage_path(tmp_path,draft);log.parent.mkdir(parents=True);log.write_text('{broken')
    before=draft.read_bytes()
    monkeypatch.setattr(portal,'ROOT',tmp_path)
    result=portal.apply_verdict(dict(id='drafts/predictors/a.md',verdict='approve',draft_digest=review_digest(fm),finding_ids=finding_ids(fm)), 'tester',True,True,True,{})
    assert result.status=='blocked' and 'lineage' in result.lower()
    assert draft.read_bytes()==before and log.read_text()=='{broken'


def test_unknown_independence_is_not_ready():
    from test_review_blockers import classify
    result=classify(report={'runs':[dict(draft_sha256='current',llm_review={'vote_reviews':[{'parsed':{'overall_verdict':'approve'}}]})]},draft_sha256='current')
    assert result['state']=='hold_infra'


def test_automatic_preflight_spends_no_votes_on_unknown_reconstruction(tmp_path, monkeypatch, automatic_approval_enabled):
    monkeypatch.setattr(ar,'ROOT',tmp_path)
    monkeypatch.setattr(ar,'parse_markdown',lambda p:({'created_by':'agent:source-repair'},''))
    monkeypatch.setattr(ar,'run_deterministic_checks',lambda *a,**k:[])
    monkeypatch.setattr(ar,'compute_verdict',lambda *a,**k:ar.Verdict.ELIGIBLE)
    monkeypatch.setattr(ar,'classify_tier',lambda *a,**k:('A',[]))
    monkeypatch.setattr(ar,'llm_second_opinion',lambda *a,**k:pytest.fail('must not spend votes'))
    verdict,_,report=ar.review_one(tmp_path/'draft.md',llm_review=True,write_sidecar=False)
    assert verdict==ar.Verdict.DEFER and report['preflight_hold'] and report['vote_reviews']==[]


def test_human_audit_evidence_roles_and_quantity_context():
    import source_check_core as core
    rows={'passages':[dict(evidence_id='r',source={'text':'The current result was significant.'},classifications={'A':'current_result','B':'current_result'}),
                      dict(evidence_id='m',source={'text':'A background claim about swallowing.'},classifications={'A':'prior_study','B':'prior_study'})]}
    card=dict(decision='draft',kind='predictor',bucket='predictors',method='LSM',entity_id='factor',target_kind='impairment',
              sample_n=42,population='42 participants',timing='Chronic',optional_pending=[],claim='A significant association',direction='no_effect',
              passages=[dict(source_id='r',supports='claim'),dict(source_id='m',supports='method'),dict(source_id='r',supports='sample')])
    prepared,_=core.prepare_card(card,{'evidence_ids':['r']},rows)
    assert prepared['decision']=='hold'
    assert 'evidence_role_conflict:method' in prepared['reason'] and 'direction_wording_check' in prepared['reason']
    card['quantity_kind']='spatial_overlap'
    prepared,_=core.prepare_card(card,{'evidence_ids':['r']},rows)
    assert 'spatial_overlap_not_behavioral_association' in prepared['reason']


def test_damaged_numeric_vote_is_a_focused_page_check_not_infrastructure(monkeypatch):
    from test_review_blockers import classify,entry
    fm=entry()
    problem=dict(code='numeric_text_layer_damaged',finding_id='f1',field='statistics.r',claim_number='-0.948',page=3,source_quote='r0.948 in the damaged layer',detail='numeric source quote does not contain the compared number')
    report=dict(draft_sha256='current',llm_review=dict(independent=True,incomplete=False,vote_reviews=[dict(parsed={'overall_verdict':'approve'},problems=[problem['detail']],numeric_problems=[problem],incomplete=False)]))
    triage=classify(fm,report={'runs':[report]},draft_sha256='current')
    assert triage['state']=='focused_1'
    assert triage['blockers'][0]['code']=='numeric_text_layer_damaged'
    assert triage['blockers'][0]['page']==3


def test_unknown_author_preflight_cannot_make_ready_lane():
    from test_review_blockers import classify,entry
    fm=entry();fm['created_by']='agent:unknown-reconstructor'
    report={'runs':[dict(draft_sha256='current',llm_review=dict(preflight_hold=True,independent=False,vote_reviews=[]))]}
    triage=classify(fm,report=report,draft_sha256='current')
    assert triage['state']=='focused_1' and triage['blockers'][0]['code']=='agent_authored'


def test_structurally_valid_thinking_fallback_remains_incomplete(monkeypatch):
    import ollama_client as client
    import model_config
    monkeypatch.setattr(model_config,'review_profile',lambda *a:dict(think=True,think_budget=2,answer_budget=50))
    calls=[]
    def chat(*args,**kwargs):
        calls.append(kwargs)
        if len(calls)==1:raise client.ThinkingBudgetExceeded('budget exhausted')
        return {'text':json.dumps({'overall_verdict':'approve'})}
    monkeypatch.setattr(client,'chat',chat)
    monkeypatch.setattr(ar,'_validate_llm_payload',lambda *a:[])
    result=ar._one_llm_pass('paper','reviewer:1','http://localhost:11434',['f1'],0,123)
    assert result['parsed']['overall_verdict']=='approve'
    assert result['incomplete'] and any('not a valid approval vote' in p for p in result['problems'])
