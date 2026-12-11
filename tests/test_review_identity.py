import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from review_identity import independent
import promote

class Identity(unittest.TestCase):
    def test_real_provenance(self):
        for prefix in ('agent:', 'agent:ollama-extract-cli/', 'agent:ollama-refocus-cli/', 'model:'):
            self.assertFalse(independent(prefix+'gemma4:31b','gemma4:31b'))
            self.assertTrue(independent(prefix+'gemma4:31b','gemma4:26b'))
        self.assertFalse(independent('agent:unknown-tool','gemma4:31b'))
        self.assertTrue(promote.validate_review_args('model:gemma4:31b','A','agent:gemma4:26b',{'created_by':'agent:gemma4:31b'}))
        with self.assertRaises(ValueError): promote.normalize_reviewer('human:')

if __name__=='__main__': unittest.main()


def test_converter_identity_requires_complete_consistent_finding_provenance():
    from review_identity import recorded_extractor
    fm = {"created_by": "agent:relationship-converter", "findings": [
        {"provenance": {"extracted_by": "model:gemma4:31b"}}]}
    assert recorded_extractor(fm) == "model:gemma4:31b"
    fm["findings"].append({})
    assert recorded_extractor(fm) is None
    fm["findings"][-1] = {"provenance": {"extracted_by": "model:qwen3.8:27b"}}
    assert recorded_extractor(fm) is None
    fm["created_by"] = "agent:unknown-converter"
    assert recorded_extractor(fm) == "agent:unknown-converter"


def test_screening_uses_finding_citation_not_unit_suffix(tmp_path, monkeypatch):
    import auto_review as ar
    import screening
    path = tmp_path / 'thing__Paper2020__U009.md'
    path.write_text('---\nfindings:\n- citation: "@Paper2020"\n---\n')
    monkeypatch.setattr(ar, '_SCREENING_BY_KEY', {'@Paper2020': {'id': 'C1'}})
    monkeypatch.setattr(screening, 'stage_of', lambda c: ('included', None))
    assert ar.screening_block(path) is None
    path.write_text('---\nfindings:\n- citation: "@Other2020"\n---\n')
    assert 'not in the screening register' in ar.screening_block(path)


def test_model_disagreement_stays_in_deferred_queue(tmp_path, monkeypatch, automatic_approval_enabled):
    import auto_review as ar
    monkeypatch.setattr(ar, 'ROOT', tmp_path)
    monkeypatch.setattr(ar, 'parse_markdown', lambda p: ({}, ''))
    monkeypatch.setattr(ar, 'run_deterministic_checks', lambda *a, **k: [])
    monkeypatch.setattr(ar, 'compute_verdict', lambda *a, **k: ar.Verdict.ELIGIBLE)
    monkeypatch.setattr(ar, 'classify_tier', lambda *a, **k: ('A', []))
    monkeypatch.setattr(ar, 'llm_second_opinion', lambda *a, **k: {'verdict_override': None})
    verdict, _, _ = ar.review_one(tmp_path/'draft.md', llm_review=True, write_sidecar=False)
    assert verdict == ar.Verdict.DEFER


def test_only_converter_source_task_can_be_satisfied_automatically():
    mark = {'id': 'relationship-source-check', 'by': 'agent:relationship-converter'}
    assert promote.automatic_source_mark(mark, 'model:qwen3.8:27b')
    assert not promote.automatic_source_mark(dict(mark, by='human:Reviewer'), 'model:qwen3.8:27b')
    assert not promote.automatic_source_mark(dict(mark, id='check-table'), 'model:qwen3.8:27b')


def test_existing_paper_target_requires_consolidation(tmp_path):
    import auto_review as ar
    folder = tmp_path/'predictors';folder.mkdir()
    (folder/'factor.md').write_text('---\nfindings:\n- citation: "@Paper2020"\n  target: naming\n---\n')
    fm = {'id': 'factor', 'findings': [{'id': 'f1', 'citation': '@Paper2020', 'target': 'naming',
          'strength': 'moderate', 'provenance': {'confidence': 'high'}}]}
    checks = [ar.Check('schema_valid', True, True), ar.Check('pdf_quote_match',True,True,['matched 1/1'])]
    tier, reasons = ar.classify_tier(fm, checks, tmp_path/'drafts/predictors/factor.md', root=tmp_path)
    assert tier == 'B' and any('consolidation' in reason for reason in reasons)


def test_reviewer_sees_qualifications_and_imaging_fields():
    import auto_review as ar
    fm = {"id": "test", "findings": [{"id": "f1", "notes": "A source qualification",
          "imaging_details": {"reference_space": "MNI"}, "confounders_controlled": ["age"]}]}
    prompt = ar._build_llm_prompt(fm, [], "source", "A")
    assert "A source qualification" in prompt and "reference_space: MNI" in prompt
    assert "confounders_controlled:" in prompt
