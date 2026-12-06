"""Check the guard between PR gate evidence and its independent rerun."""

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from clauseguard_pr_gate import CASE, read_regression
from evaltrace.business import R023_CONTRACT


class PullRequestEvidenceTests(unittest.TestCase):
    def test_report_bound_to_the_pr_revisions_and_digest(self):
        pull_request = {"repository": "test/ClauseGuard", "number": 1}
        revisions = {"baseline": "baseline", "candidate": "candidate"}
        document = {
            "pull_request": pull_request,
            "revisions": revisions,
            "case": CASE,
            "verdict": "regression",
            "exit_code": 2,
            "threshold_route_enabled": True,
            "responses": {
                "baseline": {"passed": True, "status": 200, "refused": False, "trace_id": "base",
                             "answer": "满99减10", "citations": [R023_CONTRACT["citation"]]},
                "candidate": {"passed": False, "status": 200, "refused": False, "trace_id": "head",
                              "answer": "满199减10", "citations": [R023_CONTRACT["citation"]]},
            },
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "gate.json"
            payload = json.dumps(document).encode()
            path.write_bytes(payload)
            digest = hashlib.sha256(payload).hexdigest()
            self.assertEqual(read_regression(path, digest, pull_request, revisions), document)
            for checksum, pr, commits, message in (
                ("0" * 64, pull_request, revisions, "SHA-256"),
                (digest, {**pull_request, "number": 2}, revisions, "different pull request"),
                (digest, pull_request, {**revisions, "candidate": "next"}, "different pull request"),
            ):
                with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                    read_regression(path, checksum, pr, commits)

            document["responses"]["candidate"]["status"] = 503
            payload = json.dumps(document).encode()
            path.write_bytes(payload)
            with self.assertRaisesRegex(ValueError, "confirmed business regression"):
                read_regression(path, hashlib.sha256(payload).hexdigest(), pull_request, revisions)
