import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import automatic_approval as gate


@pytest.mark.parametrize('state',[None,{},[],{'status':'paused'},{'status':'enabled'},{'status':'enabled','human_decision':{'by':'agent:test','evidence':'not human'}}])
def test_missing_paused_or_unattested_state_refuses(tmp_path,state):
    if state is not None:
        p=tmp_path/'config/automatic_approval.json';p.parent.mkdir();p.write_text(json.dumps(state))
    with pytest.raises(ValueError,match='paused'):
        gate.require_enabled(tmp_path)


def test_active_fixture_requires_explicit_human_decision(tmp_path):
    p=tmp_path/'config/automatic_approval.json';p.parent.mkdir();p.write_text(json.dumps({'status':'enabled','human_decision':{'by':'human:test-reviewer','evidence':'test fixture decision'}}))
    gate.require_enabled(tmp_path)
    p.write_text('{broken')
    with pytest.raises(ValueError,match='paused'):gate.require_enabled(tmp_path)


def test_paused_entry_points_do_not_read_drafts_or_call_models(tmp_path):
    import auto_review as AR
    import promote as P
    import repair_for_auto_review as R
    import chapter_auto_review as C
    import chapter_review as CR
    absent=tmp_path/'drafts/predictors/absent.md'
    with patch.object(AR,'ROOT',tmp_path), patch.object(P,'ROOT',tmp_path), patch.object(C,'ROOT',tmp_path):
        with pytest.raises(ValueError,match='paused'):AR.review_one(absent,llm_review=True)
        with pytest.raises(ValueError,match='paused'):P.cmd_approve(SimpleNamespace(approve=str(absent),reviewer='model:test:1'))
        with pytest.raises(ValueError,match='paused'):R.prepare(absent,'author:1','reviewer:1',execute=True)
        with pytest.raises(ValueError,match='paused'):C.review_finding({}, {}, absent, {}, 'test:1', 'hash')
        status,reason=CR.apply_record(tmp_path,{},'model:test:1',True,True,True)
        assert status=='blocked' and 'paused' in reason
    assert not (tmp_path/'predictors').exists()


def test_pending_model_journal_is_preserved_while_paused(tmp_path):
    from promotion_transaction import recover
    journal=tmp_path/'journal.json'
    journal.write_text(json.dumps({'done':False,'line':'MODEL-APPROVED | reviewer: model:test:1'}))
    before=journal.read_bytes()
    with pytest.raises(ValueError,match='paused'):recover(tmp_path,journal)
    assert journal.read_bytes()==before
