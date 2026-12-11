#!/usr/bin/env python3
"""
test_portal.py — the review portal's two Python halves, without Cloudflare or a browser:
publish_portal.py mirrors annotated PDFs into the bucket by licence (index in portal/papers.json);
portal_import.py applies the records the portal writes (screen, edit, mark, comment,
verdict) under the reviewer's name and refuses what no longer matches.

    python tests/test_portal.py
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]  # repository root
sys.path.insert(0, str(ROOT / "scripts"))

DRAFT = """---
schema_version: 2.8
id: left_angular_gyrus
name: Left angular gyrus
kind: atlas
status: draft
created_by: agent:test
created_on: 2026-11-05
hemisphere: left
findings:
- id: f1
  target: anomia
  target_kind: impairment
  claim: Damage to the left angular gyrus is associated with poorer naming accuracy.
  direction: likely
  relationship: causal
  citation: '@TestPaper2020'
  method: VLSM
  strength: moderate
  source_passages:
  - {section: Abstract, page: 1, quote: Damage to the left angular gyrus was associated with poorer naming., supports: claim}
---
Test draft.
"""


class Publish(unittest.TestCase):
    def test_sync_mirrors_pdfs_by_licence_and_writes_the_index(self):
        import publish_portal as P
        with tempfile.TemporaryDirectory() as d:
            papers = Path(d) / "papers"; index = Path(d) / "papers.json"
            papers.mkdir()
            for k in ("Open2020", "Closed2021", "Unknown2022"):
                (papers / f"{k}_annotated.pdf").write_bytes(b"%PDF-1.4 " + k.encode())
            (papers / "Closed2021.pdf").write_bytes(b"%PDF-1.4 source")       # not annotated: a source, never uploaded
            lic = {"@Open2020": {"category": "cc", "label": "CC BY 4.0"}, "@Closed2021": {"category": "rights_reserved"}}
            bucket: dict[str, str] = {}
            calls: list[tuple] = []
            abstracts = Path(d) / "abstracts.jsonl"; abstracts.write_text('{"id": "C1", "abstract": "x"}\n')

            class Done:
                returncode = 0; stderr = ""
            def put(obj, path, ctype):
                calls.append(("put", obj)); bucket[obj] = Path(path).name; return Done()
            def delete(obj):
                calls.append(("delete", obj)); bucket.pop(obj, None); return Done()
            saved = P.licences
            P.licences = lambda root=None: lic
            try:
                out = P.sync_pdfs(papers, "test-bucket", index_path=index, put=put, delete=delete, abstracts_path=abstracts, fulltext={})
                self.assertEqual(sorted(bucket), ["cc/Open2020_annotated.pdf", "pdf/Closed2021_annotated.pdf", "pdf/Unknown2022_annotated.pdf", "private/abstracts.jsonl"])
                self.assertEqual(out["abstracts"]["object"], "private/abstracts.jsonl")
                self.assertTrue(out["papers"]["@Open2020"]["public"])
                self.assertEqual(out["papers"]["@Unknown2022"]["annotated"], "pdf/Unknown2022_annotated.pdf")   # unknown licence stays private
                self.assertEqual(len(out["papers"]["@Open2020"]["sha256"]), 64)
                self.assertEqual(out["sources"]["keys"], ["@Closed2021"])
                self.assertTrue(index.exists())
                # nothing changed → nothing uploaded
                calls.clear()
                P.sync_pdfs(papers, "test-bucket", index_path=index, put=put, delete=delete, abstracts_path=abstracts, fulltext={})
                self.assertEqual(calls, [])
                # licence changes → the object moves; a re-annotated file is re-put; a removed one is deleted
                lic["@Open2020"] = {"category": "rights_reserved"}
                (papers / "Closed2021_annotated.pdf").write_bytes(b"%PDF-1.4 Closed2021 v2")
                (papers / "Unknown2022_annotated.pdf").unlink()
                out = P.sync_pdfs(papers, "test-bucket", index_path=index, put=put, delete=delete, abstracts_path=abstracts, fulltext={})
                self.assertEqual(sorted(bucket), ["pdf/Closed2021_annotated.pdf", "pdf/Open2020_annotated.pdf", "private/abstracts.jsonl"])
                self.assertIn(("delete", "cc/Open2020_annotated.pdf"), calls)
                self.assertIn(("put", "pdf/Closed2021_annotated.pdf"), calls)
                self.assertNotIn("@Unknown2022", out["papers"])
                # a dry run touches nothing
                calls.clear(); before = index.read_text()
                (papers / "New2023_annotated.pdf").write_bytes(b"%PDF-1.4 new")
                P.sync_pdfs(papers, "test-bucket", dry=True, index_path=index, put=put, delete=delete, abstracts_path=abstracts, fulltext={})
                self.assertEqual(calls, []); self.assertEqual(index.read_text(), before)
                # the build reads the index, not the papers folder
                loaded = P.load_index(index)
                self.assertEqual(set(loaded["papers"]), {"@Open2020", "@Closed2021"})
            finally:
                P.licences = saved

    def test_source_pdfs_available_during_title_abstract_screening(self):
        import publish_portal as P
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            papers = Path(d)
            for cid in ("C0001", "C0002", "C0003", "C0004"):
                (papers / f"{cid}_Paper.pdf").write_bytes(b"%PDF-1.4")
            rows = [{"id": cid, "stage": stage, "pdf_file": f"{cid}_Paper.pdf"}
                    for cid, stage in (("C0001", "awaiting_ta"), ("C0002", "unsure_ta"),
                                       ("C0003", "excluded_ft"), ("C0004", "included"))]
            with patch.object(P.S, "load_candidates", return_value=[]), \
                 patch.object(P.S, "kb_facts", return_value={}), \
                 patch.object(P.S, "enrich", return_value=rows):
                self.assertEqual(set(P.fulltext_pdfs(papers, {})), {"C0001", "C0002", "C0004"})

    def test_full_texts_to_assess_are_mirrored_and_removed_when_decided(self):
        import publish_portal as P
        with tempfile.TemporaryDirectory() as d:
            papers = Path(d) / "papers"; index = Path(d) / "papers.json"; papers.mkdir()
            (papers / "Smith2020.pdf").write_bytes(b"%PDF-1.4 smith")
            (papers / "C0002_download name.pdf").write_bytes(b"%PDF-1.4 c2")
            bucket: dict[str, str] = {}

            class Done:
                returncode = 0; stderr = ""
            put = lambda obj, path, ctype: (bucket.__setitem__(obj, Path(path).name), Done())[1]
            delete = lambda obj: (bucket.pop(obj, None), Done())[1]
            ft = {"C0001": papers / "Smith2020.pdf", "C0002": papers / "C0002_download name.pdf"}
            out = P.sync_pdfs(papers, "b", index_path=index, put=put, delete=delete, abstracts_path=Path(d) / "none", fulltext=ft)
            self.assertEqual(bucket, {"pdf/C0001_fulltext.pdf": "Smith2020.pdf", "pdf/C0002_fulltext.pdf": "C0002_download name.pdf"})
            self.assertEqual(out["fulltext"]["C0002"]["object"], "pdf/C0002_fulltext.pdf")
            # C0001 decided → its copy leaves the bucket; C0002 unchanged → not re-sent
            bucket["pdf/C0002_fulltext.pdf"] = "kept"
            out = P.sync_pdfs(papers, "b", index_path=index, put=put, delete=delete, abstracts_path=Path(d) / "none", fulltext={"C0002": ft["C0002"]})
            self.assertEqual(bucket, {"pdf/C0002_fulltext.pdf": "kept"})
            self.assertEqual(set(P.load_index(index)["fulltext"]), {"C0002"})


class Import(unittest.TestCase):
    def setUp(self):
        import portal_import as PI
        self.PI = PI
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "drafts" / "regions").mkdir(parents=True)
        (self.tmp / "logs" / "portal" / "inbox").mkdir(parents=True)
        self.draft = self.tmp / "drafts" / "regions" / "left_angular_gyrus__TestPaper2020.md"
        self.draft.write_text(DRAFT, encoding="utf-8")
        self.saved = {k: getattr(PI, k) for k in ("ROOT", "INBOX", "APPLIED", "LOG", "REVIEWERS", "LEDGER")}
        PI.ROOT = self.tmp
        PI.INBOX = self.tmp / "logs" / "portal" / "inbox"
        PI.APPLIED = self.tmp / "logs" / "portal" / "applied"
        PI.LOG = self.tmp / "logs" / "extraction_log.md"
        PI.REVIEWERS = self.tmp / "reviewers.yaml"
        PI.LEDGER = self.tmp / "logs" / "portal" / "ledger.jsonl"   # never the repository's ledger
        PI.REVIEWERS.write_text(yaml.safe_dump({"reviewers": {"m@uq.edu.au": {"name": "michele", "approver": True},
                                                               "alex@example.org": {"name": "alex", "approver": False}}}), encoding="utf-8")

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(self.PI, k, v)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_who(self):
        t = self.PI.reviewers()
        self.assertEqual(self.PI.who("M@UQ.edu.au", t), ("michele", True, True))
        self.assertEqual(self.PI.who("alex@example.org", t), ("alex", False, True))
        self.assertEqual(self.PI.who("new.person@x.org", t), ("new_person", False, False))

    def test_edit_mark_comment_verdict(self):
        PI = self.PI
        rel = "drafts/regions/left_angular_gyrus__TestPaper2020.md"
        state: dict = {}
        msg = PI.apply_edit({"id": rel, "finding": "f1", "submitted": "2026-11-05T10:00:00Z",
                             "fields": {"strength": {"old": "moderate", "new": "strong"}, "direction": {"old": "unlikely", "new": "mixed"}},
                             "passages_added": [{"page": 3, "quote": "Poorer naming was associated with damage.", "supports": "statistics"}]},
                            "alex", True, state)
        self.assertIn("strength", msg)
        self.assertIn("stale: direction", msg)
        fm, _ = PI.parse_markdown(self.draft)
        f = fm["findings"][0]
        self.assertEqual(f["strength"], "strong")
        self.assertEqual(f["direction"], "likely")                       # stale edit not applied
        self.assertEqual(len(f["source_passages"]), 2)
        self.assertEqual(f["edits"][0], {"by": "human:alex", "date": "2026-11-05", "fields": ["source_passages", "strength"], "via": "portal"})
        msg = PI.apply_mark({"id": rel, "page": 3, "quote": "Our findings replicate earlier reports.", "note": "x", "submitted": "2026-11-05"}, "alex", True, state)
        self.assertIn("mark m1", msg)
        self.assertIn("already present", PI.apply_mark({"id": rel, "page": 3, "quote": "Our findings replicate earlier reports."}, "alex", True, state))
        PI.apply_comment({"id": rel, "finding": "f1", "text": "check the threshold", "submitted": "2026-11-05"}, "alex", True, state)
        fm, _ = PI.parse_markdown(self.draft)
        self.assertEqual(fm["reviewer_marks"][0]["status"], "pending")
        self.assertEqual(fm["findings"][0]["portal_comments"][0]["by"], "human:alex")
        # a non-approver's approve is an opinion; an approver's approve would promote, but pending marks block it
        import review_binding as RB
        seen = {"draft_digest": RB.review_digest(fm), "finding_ids": RB.finding_ids(fm)}   # the draft as the portal showed it
        msg = PI.apply_verdict({"id": rel, "verdict": "approve", "rationale": "fine", "submitted": "2026-11-05", **seen,
                                "per_finding": [{"id": "f1", "verdict": "agree", "supports_approval": True}]}, "alex", False, True, True, state)
        self.assertIn("opinion", msg)
        msg = PI.apply_verdict({"id": rel, "verdict": "approve", "rationale": "fine", "submitted": "2026-11-05", **seen,
                                "per_finding": [{"id": "f1", "verdict": "agree", "supports_approval": True}]}, "michele", True, True, True, state)
        self.assertIn("reviewer marks m1 are not resolved", msg)
        self.assertEqual(msg.status, "blocked")
        fm, _ = PI.parse_markdown(self.draft)
        self.assertEqual([r["by"] for r in fm["portal_reviews"]], ["human:alex", "human:michele"])
        self.assertEqual(fm["status"], "draft")
        self.assertIn("skip: no draft", PI.apply_edit({"id": "regions/left_angular_gyrus.md", "finding": "f1", "fields": {}}, "alex", True, state))
        self.assertIn("skip: no draft", PI.apply_edit({"id": "drafts/../README.md", "finding": "f1", "fields": {}}, "alex", True, state))

    def test_outcome_measurement_edit_is_structured_and_stale_safe(self):
        rel = "drafts/regions/left_angular_gyrus__TestPaper2020.md"
        m = {"status": "identified", "instruments": [{"name": "Boston Naming Test"}], "metric": "Total correct"}
        rec = {"id": rel, "finding": "f1", "fields": {"outcome_measurement": {"old": None, "new": m}}}
        self.PI.apply_edit(rec, "alex", True, {})
        fm, _ = self.PI.parse_markdown(self.draft)
        self.assertEqual(fm['findings'][0]['outcome_measurement'], m)
        self.assertEqual(fm['status'], 'draft')
        self.assertEqual(fm['findings'][0]['target'], 'anomia')
        rec['fields']['outcome_measurement']['new'] = {**m, 'metric': 'Changed score'}
        self.assertIn('stale: outcome_measurement', self.PI.apply_edit(rec, 'alex', True, {}))
        rec['fields']['outcome_measurement'] = {'old': m, 'new': {'status': 'identified', 'instruments': []}}
        self.assertIn('invalid structured measurement', self.PI.apply_edit(rec, 'alex', True, {}))
        fm, _ = self.PI.parse_markdown(self.draft)
        self.assertEqual(fm['findings'][0]['outcome_measurement'], m)

    def test_source_flag_resolution_requires_authority_exact_version_and_audit(self):
        import review_binding as RB
        PI = self.PI
        rel = str(self.draft.relative_to(self.tmp))
        fm, body = PI.parse_markdown(self.draft)
        fm['reviewer_marks'] = [{'id': 'relationship-source-check', 'status': 'pending', 'note': 'Check the population.', 'page': 1, 'quote': 'Original source', 'by': 'agent:converter'}]
        PI._write(self.draft, fm, body)
        bound = RB.binding(fm)
        self.assertEqual(bound['reviewer_marks'][0]['note'], 'Check the population.')
        rec = {'id': rel, 'draft_digest': bound['digest'], 'finding_ids': bound['findings'], '_record': 'resolution-1.json',
               'submitted': '2026-11-26T03:00:00Z', 'resolutions': [{'id': 'relationship-source-check', 'confirmed': True, 'note': 'Verified participants on page 1.'}]}
        before = self.draft.read_bytes()
        self.assertEqual(PI.apply_resolution(rec, 'alex', False, True, {}).status, 'blocked')
        self.assertEqual(PI.apply_resolution({**rec, 'draft_digest': 'sha256:old'}, 'michele', True, True, {}).status, 'stale')
        self.assertEqual(PI.apply_resolution({**rec, 'finding_ids': ['other']}, 'michele', True, True, {}).status, 'stale')
        for rows in [[], [{'id': 'missing', 'confirmed': True, 'note': 'checked'}], [{'id': 'relationship-source-check', 'confirmed': False, 'note': 'checked'}], [{'id': 'relationship-source-check', 'confirmed': True, 'note': ' '}], rec['resolutions'] * 2]:
            self.assertEqual(PI.apply_resolution({**rec, 'resolutions': rows}, 'michele', True, True, {}).status, 'blocked')
        PI.apply_resolution(rec, 'michele', True, False, {})
        self.assertEqual(self.draft.read_bytes(), before)
        self.assertEqual(PI.apply_resolution(rec, 'michele', True, True, {}).status, 'applied')
        after = self.draft.read_bytes()
        fm, _ = PI.parse_markdown(self.draft)
        self.assertEqual(fm['status'], 'draft')
        self.assertEqual(RB.open_obligations(fm), [])
        self.assertNotEqual(RB.review_digest(fm), bound['digest'])
        mark = fm['reviewer_marks'][0]
        self.assertEqual(mark['by'], 'agent:converter')
        self.assertEqual(mark['resolved_by'], 'human:michele')
        self.assertEqual(mark['result'], 'Verified participants on page 1.')
        self.assertEqual(mark['resolution_record'], 'resolution-1.json')
        self.assertEqual(PI.apply_resolution(rec, 'michele', True, True, {}).status, 'applied')
        self.assertEqual(self.draft.read_bytes(), after)
        # Adding an ordinary mark works even alongside the converter's named flag.
        PI.apply_mark({'id': rel, 'page': 2, 'quote': 'Another concern.'}, 'michele', True, {})
        fm, _ = PI.parse_markdown(self.draft)
        self.assertEqual(RB.open_obligations(fm), ['m1'])

    def test_passage_correction_retains_original_and_rejects_stale_text(self):
        import copy
        PI = self.PI
        fm, _ = PI.parse_markdown(self.draft)
        old = copy.deepcopy(fm['findings'][0]['source_passages'][0])
        new = {**old, 'quote': 'Corrected quotation from the PDF.', 'page': 2}
        rec = {'id': str(self.draft.relative_to(self.tmp)), 'finding': 'f1',
               '_record': 'correction.json', 'passages_edited': [{'index': 0, 'old': old, 'new': new}]}
        PI.apply_edit(rec, 'michele', True, {})
        saved, _ = PI.parse_markdown(self.draft)
        self.assertEqual(saved['findings'][0]['source_passages'][0], new)
        self.assertEqual(saved['findings'][0]['edits'][0]['passages'][0]['old'], old)
        self.assertIsNot(saved['findings'][0]['source_passages'][0],
                         saved['findings'][0]['edits'][0]['passages'][0]['new'])
        before = self.draft.read_bytes()
        PI.apply_edit(rec, 'michele', True, {})  # idempotent import
        self.assertEqual(self.draft.read_bytes(), before)
        stale = PI.apply_edit({**rec, '_record': 'different.json'}, 'michele', True, {})
        self.assertEqual(stale.status, 'stale')
        self.assertEqual(self.draft.read_bytes(), before)

    def test_passage_correction_cannot_change_support_or_remove_evidence(self):
        PI = self.PI
        fm, _ = PI.parse_markdown(self.draft)
        old = fm['findings'][0]['source_passages'][0]
        before = self.draft.read_bytes()
        for invalid in ({'quote': ''}, {'page': 0}, {'page': True}, {'supports': 'sample'}):
            msg = PI.apply_edit({'id': str(self.draft.relative_to(self.tmp)), 'finding': 'f1',
                'passages_edited': [{'index': 0, 'old': old, 'new': {**old, **invalid}}]}, 'michele', True, {})
            self.assertEqual(msg.status, 'blocked')
            self.assertEqual(self.draft.read_bytes(), before)

    def test_shared_sample_provenance_is_saved_without_approving_the_finding(self):
        import review_binding as RB
        fm, _ = self.PI.parse_markdown(self.draft)
        origin = {"kind": "shared_sample_check", "mode": "reused", "checked_by": "alex@example.org",
                  "checked_at": "2026-11-30T04:00:00Z", "pdf_fingerprint": "a" * 16,
                  "source": {"draft": "drafts/regions/other__TestPaper2020.md", "finding": "f2",
                             "passage": "0", "draft_digest": "sha256:" + "a" * 64}}
        record = {"id": str(self.draft.relative_to(self.tmp)), "verdict": None,
                  "submitted": "2026-11-30", "draft_digest": RB.review_digest(fm),
                  "finding_ids": RB.finding_ids(fm),
                  "per_finding": [{"id": "f1", "verdict": None, "supports_approval": False,
                                   "passages": {"0": "fine"}, "passage_check_sources": {"0": origin}}]}
        self.PI.apply_verdict(record, "alex", False, True, False, {})
        saved, _ = self.PI.parse_markdown(self.draft)
        evidence = saved["portal_reviews"][0]["findings"][0]
        self.assertEqual(evidence["passage_check_sources"]["0"], origin)
        self.assertEqual(evidence["passages"], {"0": "fine"})
        self.assertNotIn("verdict", evidence)
        self.assertEqual(saved["status"], "draft")
        self.assertEqual(RB.review_digest(saved), RB.review_digest(fm))

    def test_pdf_upload_lands_in_papers(self):
        PI = self.PI
        saved = (PI.PAPERS, PI.PORTAL, dict(PI.FETCH), PI.S.load_candidates)
        papers = self.tmp / "papers"; papers.mkdir()
        PI.PAPERS = papers; PI.PORTAL = self.tmp / "portal"; (PI.PORTAL / ".uploads").mkdir(parents=True)
        cands = [{"id": "C0001", "title": "A paper with a key", "key": "@Smith2020"},
                 {"id": "C0002", "title": "A paper without a key"},
                 {"id": "C0003", "title": "A duplicate", "duplicate_of": "C0001"}]
        PI.S.load_candidates = lambda *a, **k: cands
        pdf = b"%PDF-1.4\n" + b"x" * 2000
        import hashlib
        sha = hashlib.sha256(pdf).hexdigest()
        got, deleted = [], []
        def fake_get(bucket, obj, dest):
            got.append((bucket, obj)); dest.write_bytes(pdf); return None
        PI.FETCH["get"] = fake_get
        PI.FETCH["delete"] = lambda bucket, obj: deleted.append((bucket, obj)) or None
        try:
            state: dict = {"citation_keys": {"jones2019", "lee2018"}}   # as if in citations.md
            rec = {"id": "C0001", "name": "smith.pdf", "bytes": len(pdf), "sha256": sha, "bucket": "b", "object": "uploads/c0001.pdf"}
            self.assertIn("would fetch", PI.apply_pdf(rec, "alex", False, state))
            msg = PI.apply_pdf(rec, "alex", True, state)
            self.assertIn("papers/C0001_Smith2020.pdf", msg)
            self.assertEqual((papers / "C0001_Smith2020.pdf").read_bytes(), pdf)
            self.assertEqual(got, [("b", "uploads/c0001.pdf")]); self.assertEqual(deleted, [("b", "uploads/c0001.pdf")])
            # second upload for the same paper: discarded, bucket copy removed
            self.assertIn("already in papers/", PI.apply_pdf(rec, "sam", True, state)); self.assertEqual(len(deleted), 2)
            # no key → named after the candidate, linked as pdf_file
            rec2 = {"id": "C0002", "name": "Some Journal (2021).pdf", "bytes": len(pdf), "sha256": sha, "bucket": "b", "object": "uploads/c0002.pdf"}
            msg = PI.apply_pdf(rec2, "alex", True, state)
            self.assertIn("linked to C0002", msg)
            self.assertTrue((papers / "C0002_Some Journal (2021).pdf").exists())
            self.assertEqual(cands[1]["pdf_file"], "C0002_Some Journal (2021).pdf"); self.assertTrue(state["candidates_dirty"])
            # a citation key straight from a draft view; a wrong checksum; a duplicate; an unknown id
            self.assertIn("papers/Jones2019.pdf", PI.apply_pdf({"id": "@Jones2019", "name": "j.pdf", "sha256": sha, "bucket": "b", "object": "uploads/jones2019.pdf"}, "alex", True, state))
            self.assertIn("does not match", PI.apply_pdf({"id": "@Lee2018", "sha256": "0" * 64, "bucket": "b", "object": "uploads/lee2018.pdf"}, "alex", True, state))
            self.assertFalse((papers / "Lee2018.pdf").exists())
            self.assertIn("duplicate", PI.apply_pdf({"id": "C0003", "bucket": "b", "object": "x"}, "alex", True, state))
            self.assertIn("skip: no candidate", PI.apply_pdf({"id": "C0999", "bucket": "b", "object": "x"}, "alex", True, state))
            # a local (portal_dev.py) upload is copied from portal/.uploads and removed there
            local = PI.PORTAL / ".uploads" / "c0004.pdf"; local.write_bytes(pdf); local.with_suffix(".json").write_text("{}")
            cands.append({"id": "C0004", "title": "Local", "key": "@Local2022"})
            self.assertIn("papers/C0004_Local2022.pdf", PI.apply_pdf({"id": "C0004", "sha256": sha, "local_path": "portal/.uploads/c0004.pdf"}, "alex", True, state))
            self.assertFalse(local.exists()); self.assertFalse(local.with_suffix(".json").exists())
            self.assertEqual(state["pdfs_added"], 4)
        finally:
            PI.PAPERS, PI.PORTAL = saved[0], saved[1]; PI.FETCH.update(saved[2]); PI.S.load_candidates = saved[3]

    def test_run_moves_applied_records(self):
        PI = self.PI
        rel = "drafts/regions/left_angular_gyrus__TestPaper2020.md"
        (PI.INBOX / "20261105T100000Z_comment_alex_x.json").write_text(json.dumps({"kind": "comment", "id": rel, "text": "hi", "reviewer": "alex@example.org", "submitted": "2026-11-05T10:00:00Z"}), encoding="utf-8")
        (PI.INBOX / "20261105T100001Z_edit_alex_y.json").write_text(json.dumps({"kind": "edit", "id": "drafts/regions/missing.md", "finding": "f1", "fields": {}, "reviewer": "alex@example.org"}), encoding="utf-8")
        PI.run(execute=True, promote=False, only_kind=None)
        self.assertEqual([p.name for p in PI.APPLIED.glob("*.json")], ["20261105T100000Z_comment_alex_x.json"])
        self.assertEqual(len(list(PI.INBOX.glob("*.json"))), 1)       # the one that could not be applied stays
        self.assertIn("PORTAL-APPLIED", PI.LOG.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=1)


def test_upload_does_not_reorder_built_title_abstract_queue(monkeypatch, tmp_path):
    import publish_portal as P
    import screen as SC
    rows = [dict(id='C1', stage='awaiting_ta', pdf_uploaded_at='2026-11-12'),
            dict(id='C2', stage='awaiting_ta'),
            dict(id='C3', stage='awaiting_ta', pdf_uploaded_at='2026-11-13')]
    monkeypatch.setattr(SC, 'load_abstracts', lambda: {})
    monkeypatch.setattr(P.S, 'collect', lambda root: dict(candidates=rows, searches=[], reasons={}, stageLabels={}))
    monkeypatch.setattr(P.S, 'load_candidates', lambda root: rows)
    monkeypatch.setattr(P.S, 'load_strategies', lambda: {})
    monkeypatch.setattr(SC, 'rank_order', lambda *a: (['C2','C1','C3'], {}))
    bundle = P.screening_bundle(tmp_path, ta_limit=2)
    assert [r['id'] for r in bundle['candidates']] == ['C2','C1','C3']
