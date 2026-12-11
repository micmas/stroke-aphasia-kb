import copy
import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import source_check_core as core
from source_routing import anchor_region
from repair_for_auto_review import caveat_problems


def card():
    return dict(decision='draft',kind='predictor',bucket='predictors',sample_n=36,
        population='Selected cohort',timing='Concurrent',claim='Association',qualifications=[],optional_pending=[],
        passages=[{'source_id':'result','supports':'claim'},{'source_id':'sample','supports':'sample'},
                  {'source_id':'method','supports':'method'}])


def evidence(sample='Thirty-six participants were studied.', stray='An association was detected.'):
    return {'passages':[{'evidence_id':sid,'source':{'text':text}} for sid,text in
        [('result','An association was detected.'),('sample',sample),('method','A regression was fitted.'),('stray',stray)]]}


def test_selected_sample_supports_n_even_outside_result_unit():
    prepared,_=core.prepare_card(card(),{'evidence_ids':['result']},evidence())
    assert prepared['sample_n']==36


def test_unselected_stray_number_cannot_ground_sample_size():
    prepared,changes=core.prepare_card(card(),{'evidence_ids':['result','stray']},
        evidence(sample='Participants were assessed.',stray='A 36 mm voxel cluster was found.'))
    assert prepared['sample_n'] is None
    assert changes[0]['field']=='sample.n'


@pytest.mark.parametrize('status,expected',[('agreed_model_transcription',36),('disagreed',None)])
def test_n_uses_usable_visual_reading_not_corrupt_text(status,expected):
    source=evidence(sample='n=360 participants')
    source['visual_readings']={'sample':{'status':status,'transcription':'Thirty-six participants'}}
    before=copy.deepcopy(source)
    prepared,_=core.prepare_card(card(),{'evidence_ids':['result']},source)
    assert prepared['sample_n']==expected and source==before


def test_bad_raw_n_cannot_override_visual_correction():
    c=card();c['sample_n']=360
    source=evidence(sample='n=360 participants');source['visual_readings']={'sample':{'status':'agreed_model_transcription','transcription':'Thirty-six participants'}}
    prepared,_=core.prepare_card(c,{'evidence_ids':['result','sample']},source)
    assert prepared['sample_n'] is None


def test_exact_existing_region_is_not_an_outcome_suffix():
    catalog={'left_arcuate_fasciculus':{'name':'Arcuate','aliases':[]},
             'left_arcuate_fasciculus_slf':{'name':'Arcuate SLF','aliases':[]}}
    c=dict(bucket='regions',entity_id='left_arcuate_fasciculus_slf',name='Arcuate SLF')
    assert anchor_region(c,catalog)==[] and c['region_anchor']==c['entity_id']
    c['entity_id']='left_arcuate_fasciculus_slf_naming';c['name']='Naming SLF'
    assert anchor_region(c,catalog)==['outcome_specific_region_slug']


def test_name_anchor_normalization_is_audited():
    c=card();c.update(kind='tract',bucket='regions',entity_id='af',name='Arcuate',target_kind='impairment',method='LSM')
    prepared,changes=core.prepare_card(c,{'evidence_ids':['result']},evidence(),{'left_af':{'name':'Arcuate','aliases':[]}})
    assert prepared['entity_id']=='left_af'
    assert changes[0]['field']=='entity_id' and changes[0]['original']=='af' and changes[0]['replacement']=='left_af'


@pytest.mark.parametrize('field',['population','time_post_onset'])
def test_population_and_timing_caveats_are_retained(field):
    old={'sample':{field:'Selected chronic cohort; at least 12 months, not early recovery.'}}
    assert caveat_problems(old,{'sample':{field:'Stroke participants'}})
    assert not caveat_problems(old,copy.deepcopy(old))
