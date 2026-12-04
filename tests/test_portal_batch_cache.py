"""A batch must not reread the full screening register for every submitted record."""
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import portal_import as P


def test_screen_paper_and_pdf_share_one_register_load():
    candidates = [{"id": "C0001", "title": "A screening study", "screening": [], "sources": []}]
    state = {}
    with patch.object(P.S, "load_candidates", return_value=candidates) as load:
        for index, decision in enumerate(("include", "unsure")):
            result = P.apply_screen({"id": "C0001", "stage": "title_abstract",
                "decision": decision, "_record": f"screen-{index}",
                "submitted": "2026-12-04"}, "michele", True, state)
            assert not str(result).startswith("skip:"), result
        P.apply_paper({"id": "C0001", "title": "A screening study",
                       "_record": "paper-1"}, "michele", True, state)
        dest, candidate, error = P.pdf_destination({"id": "C0001", "name": "study.pdf"}, state)
        assert not error
        assert candidate is candidates[0]
        assert dest.name == "C0001_study.pdf"
        assert len(candidate["screening"]) == 2
        assert candidate["sources"][0]["record"] == "paper-1"
        load.assert_called_once_with()


def test_empty_register_is_cached():
    with patch.object(P.S, "load_candidates", return_value=[]) as load:
        state = {}
        assert P._batch_candidates(state) == []
        assert P._batch_candidates(state) == []
        load.assert_called_once_with()
