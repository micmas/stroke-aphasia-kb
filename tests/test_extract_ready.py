"""Tests for scripts/extract_ready.py PDF resolution, failure tracking, and extract.py exit status."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import extract as EX  # noqa: E402
import extract_ready as ER  # noqa: E402


def test_execute_resolves_prefixed_pdf_and_passes_citation(tmp_path: Path):
    papers = tmp_path / "papers"
    papers.mkdir()
    (papers / "C0181_Li2026.pdf").write_bytes(b"%PDF-1.4")

    row = {"id": "C0181", "key": "@Li2026", "title": "Li 2026 paper", "year": "2026",
           "doi": None, "pdf": "yes", "pdf_file": None}
    calls = []

    def fake_run(*cmd):
        calls.append(cmd)
        return 0

    with patch.object(ER, "ROOT", tmp_path), \
            patch.object(ER, "ready", return_value=[row]), \
            patch.object(ER, "_run", side_effect=fake_run):
        rc = ER.execute(None, None, False, False)

    assert rc == 0
    extract_calls = [c for c in calls if "scripts/extract.py" in c]
    assert len(extract_calls) == 1
    assert "--pdf" in extract_calls[0]
    idx_pdf = extract_calls[0].index("--pdf")
    assert extract_calls[0][idx_pdf + 1] == "papers/C0181_Li2026.pdf"
    idx_cit = extract_calls[0].index("--citation")
    assert extract_calls[0][idx_cit + 1] == "@Li2026"


def test_execute_falls_back_to_candidate_pdf_file(tmp_path: Path):
    papers = tmp_path / "papers"
    papers.mkdir()
    (papers / "custom_download.pdf").write_bytes(b"%PDF-1.4")

    row = {"id": "C9999", "key": "@Custom2026", "title": "Custom file", "year": "2026",
           "doi": None, "pdf": "yes", "pdf_file": "custom_download.pdf"}
    calls = []

    def fake_run(*cmd):
        calls.append(cmd)
        return 0

    with patch.object(ER, "ROOT", tmp_path), \
            patch.object(ER, "ready", return_value=[row]), \
            patch.object(ER, "_run", side_effect=fake_run):
        rc = ER.execute(None, None, False, False)

    assert rc == 0
    extract_calls = [c for c in calls if "scripts/extract.py" in c]
    assert len(extract_calls) == 1
    idx_pdf = extract_calls[0].index("--pdf")
    assert extract_calls[0][idx_pdf + 1] == "papers/custom_download.pdf"
    idx_cit = extract_calls[0].index("--citation")
    assert extract_calls[0][idx_cit + 1] == "@Custom2026"


def test_execute_records_failed_extraction_and_avoids_misleading_commit_message(tmp_path: Path):
    papers = tmp_path / "papers"
    papers.mkdir()
    (papers / "C0181_Li2026.pdf").write_bytes(b"%PDF-1.4")

    row = {"id": "C0181", "key": "@Li2026", "title": "Li 2026 paper", "year": "2026",
           "doi": None, "pdf": "yes", "pdf_file": None}
    calls = []

    def fake_run(*cmd):
        calls.append(cmd)
        if "scripts/extract.py" in cmd:
            return 1
        return 0

    def fake_subproc(cmd, **kwargs):
        if cmd[:3] == ["git", "status", "--porcelain"]:
            return SimpleNamespace(returncode=0, stdout="")
        if cmd[:3] == ["git", "diff", "--cached"]:
            # Simulate portal/screening metadata changed even though extraction failed
            return SimpleNamespace(returncode=1, stdout="")
        return SimpleNamespace(returncode=0, stdout="")

    with patch.object(ER, "ROOT", tmp_path), \
            patch.object(ER, "ready", return_value=[row]), \
            patch.object(ER, "_run", side_effect=fake_run), \
            patch.object(ER.subprocess, "run", side_effect=fake_subproc):
        rc = ER.execute(None, None, True, False)

    assert rc == 1
    commit_calls = [c for c in calls if c[:2] == ("git", "commit")]
    assert len(commit_calls) == 1
    assert "Extracted" not in " ".join(commit_calls[0])


def test_extract_main_exits_nonzero_on_missing_pdf(tmp_path: Path):
    rc = EX.main(["--pdf", str(tmp_path / "missing.pdf"), "--dry-run"])
    assert rc == 1
