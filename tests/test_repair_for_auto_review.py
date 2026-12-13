import copy
import json
import sys
from pathlib import Path
import pytest
import pymupdf
import yaml

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import repair_for_auto_review as repair


@pytest.mark.parametrize('failure',[None,'unresolved','truncated','identity','scientific_flag','caveat_removed'])
def test_repair_requires_source_resolution_before_writing(tmp_path,monkeypatch,failure,automatic_approval_enabled):
    pdf=tmp_path/'paper.pdf';doc=pymupdf.open();page=doc.new_page()
    page.insert_text((50,50),'Age was associated with score.');doc.save(pdf);doc.close()
    path=tmp_path/'drafts/predictors/age__Test.md';path.parent.mkdir(parents=True)
    finding=dict(id='f1',citation='@Test',target='score',target_kind='impairment',
        claim='Age was associated with score.',source_passages=[dict(page=1,quote='Age was associated with score.')],
        provenance=dict(extracted_by='model:gemma4:31b',confidence='low',flags=['core_text_check_only','human_approval_pending']))
    if failure=='scientific_flag':finding['provenance']['flags'].append('unresolved cohort overlap')
    if failure=='caveat_removed':finding['notes']='Sample denominator discrepancy remains unresolved.'
    fm=dict(id='age',findings=[finding]);original='---\n'+yaml.safe_dump(fm)+'---\n'
    path.write_text(original)
    fixed=copy.deepcopy(finding);fixed.pop('provenance')
    result=dict(decision='ready',reason='Source supports the recorded relationship.',corrected_finding=fixed,
        resolutions={'core_text_check_only':dict(resolved=True,pages=[1],note='Page 1 text and image report the same age-score association.')})
    if failure=='unresolved':result['resolutions']={}
    if failure=='identity':fixed['target']='different_outcome'
    if failure=='caveat_removed':fixed.pop('notes')
    monkeypatch.setattr(repair.ar,'ROOT',tmp_path)
    import quote_check,ollama_client
    monkeypatch.setattr(quote_check,'find_paper',lambda *a:pdf)
    calls=[]
    def chat(*a,**kw):
        calls.append('source');return dict(text=json.dumps(result),truncated_input=failure=='truncated')
    monkeypatch.setattr(ollama_client,'chat',chat)
    monkeypatch.setattr(repair.ar,'run_deterministic_checks',lambda *a:[])
    monkeypatch.setattr(repair.ar,'classify_tier',lambda *a:('A',[]))
    monkeypatch.setattr(repair.ar,'compute_verdict',lambda *a,**kw:repair.ar.Verdict.ELIGIBLE)
    monkeypatch.setattr(repair.ar,'review_many',lambda *a,**kw:calls.append('review') or {'n_promoted':1})
    outcome=repair.prepare(path,'gemma4:31b','qwen3.8:27b',execute=True)
    if failure:
        assert outcome['status']=='deferred'
        assert path.read_text()==original
        assert 'review' not in calls
        if failure=='scientific_flag':assert calls==[]
    else:
        assert outcome['status']=='reviewed'
        revised,_=repair.ar.parse_markdown(path)
        assert revised['findings'][0]['provenance']['flags']==['human_approval_pending']
        assert revised['findings'][0]['provenance']['source_repaired_by']=='model:gemma4:31b'
        assert calls==['source','review']


def test_phase_guard_checks_ranges_with_same_and_different_units():
    for text in ('2–62 days post-stroke','1 day to 3 months post-stroke'):
        assert repair.phase_problem({'sample':{'phase':'acute','time_post_onset':text}})
        assert not repair.phase_problem({'sample':{'phase':'mixed','time_post_onset':text}})
    assert not repair.phase_problem({'sample':{'phase':'chronic','time_post_onset':'8-20 months post-stroke'}})


def test_correction_schema_uses_kb_imaging_vocab_without_guessing_template():
    import jsonschema
    f=dict(id='f1',citation='@Test',target='language',target_kind='impairment',strength='weak',
        sample={'n':None,'phase':'not_reported'},imaging_details={'reference_space':'not_reported','atlases_used':[],'modalities':[]},
        lesion_mapping={'analysis':'not_reported','n_analysed':'not_reported','lesion_volume_correction':'not_reported','multiple_comparisons':'not_reported'})
    schema=repair.correction_schema(f,[])['properties']['corrected_finding']['properties']
    reference=schema['imaging_details']['properties']['reference_space']
    jsonschema.validate('other',reference)
    with pytest.raises(jsonschema.ValidationError):jsonschema.validate('MNI',reference)
    jsonschema.validate([{'modality':'T1'}],schema['imaging_details']['properties']['modalities'])
    jsonschema.validate(46,schema['lesion_mapping']['properties']['n_analysed'])
    assert 'other' in reference['enum'] and 'MNI152' in reference['enum']


def test_resolution_schema_requires_evidence_pages_even_when_not_applicable():
    import jsonschema
    finding = dict(id='f1', citation='@Test', target='language', target_kind='impairment', strength='weak')
    flag = 'not_transcribed:lesion_mapping'
    schema = repair.correction_schema(finding, [flag])['properties']['resolutions']['properties'][flag]
    resolution = dict(resolved=True, pages=[], note='The behavioral analysis used language scores only; the Methods describe no lesion mapping for this analysis.')
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(resolution, schema)
    resolution['pages'] = [4]
    jsonschema.validate(resolution, schema)
    resolution['pages'] = [0]
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(resolution, schema)


def test_correction_schema_rejects_whitespace_only_instrument_name():
    import jsonschema
    finding = dict(
        id='f1',
        citation='@Test',
        target='language',
        target_kind='impairment',
        strength='weak',
        outcome_measurement={'status': 'identified', 'instruments': [{'name': 'WAB-AQ'}]},
    )
    inst_schema = repair.correction_schema(finding, [])['properties']['corrected_finding']['properties']['outcome_measurement']['properties']['instruments']
    jsonschema.validate([{'name': 'WAB-AQ'}], inst_schema)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate([{'name': '   '}], inst_schema)


def test_caveat_problems_allows_replacing_core_untranscribed_placeholders_only():
    placeholder = repair._CORE_UNTRANSCRIBED_SAMPLE
    notes_boilerplate = repair._CORE_UNTRANSCRIBED_NOTES

    for field in ('population', 'time_post_onset'):
        old = {'sample': {field: placeholder}}
        assert repair.caveat_problems(old, {'sample': {field: '64 chronic stroke patients (>6 months post-stroke)'}}) == []
        for bad in ('', '   ', None):
            assert repair.caveat_problems(old, {'sample': {field: bad}})

        real_old = {'sample': {field: 'Selected chronic cohort; >12 months post-stroke'}}
        assert repair.caveat_problems(real_old, {'sample': {field: 'Stroke participants'}})

    old_notes = {
        'notes': f'Exposure measurement: X. Qual A. {notes_boilerplate} analysis_scope: Y.'
    }
    assert repair.caveat_problems(old_notes, {'notes': 'Exposure measurement: X. Qual A. analysis_scope: Y.'}) == []
    assert repair.caveat_problems(old_notes, {'notes': 'analysis_scope: Y.'})
    assert repair.caveat_problems(old_notes, {'notes': 'Exposure measurement: X. Qual A.'})
