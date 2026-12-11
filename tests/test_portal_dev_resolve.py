"""Tests for local portal_dev.py /api/reviews resolve & blocker_ack support."""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import portal_dev as PD  # noqa: E402


DIGEST = "sha256:" + "a" * 64


class PortalDevResolveTests(unittest.TestCase):
    def _post(self, url: str, payload: dict) -> tuple[int, dict]:
        req = urllib.request.Request(
            f"{url}/api/reviews",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def _get(self, url: str) -> tuple[int, dict]:
        with urllib.request.urlopen(f"{url}/api/reviews") as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def test_resolve_and_blocker_ack_validation_and_storage(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            dist = tmp_path / "dist"
            dist.mkdir()
            inbox = tmp_path / "inbox"
            applied = tmp_path / "applied"
            with patch.object(PD, "DIST", dist), patch.object(PD, "INBOX", inbox), patch.object(PD, "APPLIED", applied):
                srv = ThreadingHTTPServer(("127.0.0.1", 0), PD.make_handler("reviewer@example.test", "Test Reviewer"))
                thread = threading.Thread(target=srv.serve_forever, daemon=True)
                thread.start()
                base = f"http://127.0.0.1:{srv.server_address[1]}"
                try:
                    # Reject invalid resolve payloads before writing anything
                    for bad in (
                        {"kind": "resolve", "id": "drafts/predictors/x.md", "draft_digest": "bad", "finding_ids": ["f1"],
                         "resolutions": [{"id": "relationship-source-check", "confirmed": True, "note": "ok"}]},
                        {"kind": "resolve", "id": "drafts/predictors/x.md", "draft_digest": DIGEST, "finding_ids": ["f1"],
                         "resolutions": [{"id": "relationship-source-check", "confirmed": False, "note": "ok"}]},
                        {"kind": "resolve", "id": "drafts/predictors/x.md", "draft_digest": DIGEST, "finding_ids": ["f1"],
                         "resolutions": [{"id": "a", "confirmed": True, "note": " "}, ]},
                        {"kind": "resolve", "id": "drafts/predictors/x.md", "draft_digest": DIGEST, "finding_ids": ["f1"],
                         "resolutions": [{"id": "a", "confirmed": True, "note": "x"}, {"id": "a", "confirmed": True, "note": "y"}]},
                    ):
                        code, _ = self._post(base, bad)
                        self.assertEqual(code, 400)
                    self.assertFalse(inbox.exists())

                    # Reject bad blocker_ack on verdict
                    for bad_ack in (
                        "not-an-object",
                        {"code": "agent_authored", "confirmed": False, "note": "Checked."},
                        {"code": "agent_authored", "confirmed": True, "note": "  "},
                        {"code": "", "confirmed": True, "note": "Checked."},
                    ):
                        code, _ = self._post(base, {
                            "kind": "verdict",
                            "id": "drafts/predictors/x.md",
                            "draft_digest": DIGEST,
                            "finding_ids": ["f1"],
                            "verdict": "approve",
                            "blocker_ack": bad_ack,
                        })
                        self.assertEqual(code, 400)

                    # Accept batch containing both resolve and verdict with blocker_ack
                    code, out = self._post(base, {
                        "records": [
                            {
                                "kind": "resolve",
                                "id": "drafts/predictors/x.md",
                                "draft_digest": DIGEST,
                                "finding_ids": ["f1"],
                                "resolutions": [{"id": "relationship-source-check", "confirmed": True, "note": "Checked PDF pp. 2-4."}],
                            },
                            {
                                "kind": "verdict",
                                "id": "drafts/predictors/x.md",
                                "draft_digest": DIGEST,
                                "finding_ids": ["f1"],
                                "verdict": "approve",
                                "rationale": "Checked.",
                                "per_finding": [{"id": "f1", "verdict": "agree", "supports_approval": True}],
                                "blocker_ack": {"code": "agent_authored", "confirmed": True, "note": "Verified n=39 discrepancy against Table 1."},
                            },
                        ]
                    })
                    self.assertEqual(code, 200)
                    self.assertTrue(out["ok"])
                    self.assertEqual(len(out["files"]), 2)
                    saved = sorted(inbox.glob("*.json"))
                    self.assertEqual(len(saved), 2)
                    verdict_saved = [json.loads(p.read_text()) for p in saved if "_verdict_" in p.name][0]
                    self.assertEqual(verdict_saved["blocker_ack"]["code"], "agent_authored")

                    # GET /api/reviews returns inbox + review_receipts
                    gcode, gout = self._get(base)
                    self.assertEqual(gcode, 200)
                    self.assertEqual(len(gout["inbox"]), 2)
                    self.assertEqual(len(gout["review_receipts"]), 1)
                    self.assertEqual(gout["review_receipts"][0]["id"], "drafts/predictors/x.md")
                    # Repeated kinds in one send never overwrite each other.
                    code, out = self._post(base, {"records": [
                        {"kind": "mark", "id": "drafts/predictors/x.md", "page": 1, "quote": "first"},
                        {"kind": "mark", "id": "drafts/predictors/x.md", "page": 2, "quote": "second"},
                        {"kind": "verdict", "id": "drafts/predictors/x.md", "draft_digest": DIGEST, "finding_ids": ["f1"], "verdict": "agree_defer"},
                    ]})
                    self.assertEqual(code, 200)
                    self.assertEqual(len(set(out["files"])), 3)
                    records = [json.loads((inbox / Path(name).name).read_text()) for name in out["files"]]
                    self.assertEqual(len({r["submitted"] for r in records}), 1)
                    self.assertEqual([r["portal"] for r in records], ["local"] * 3)
                    self.assertEqual(len(list(inbox.glob("*.json"))), 5)
                finally:
                    srv.shutdown()
                    srv.server_close()


if __name__ == "__main__":
    unittest.main()
