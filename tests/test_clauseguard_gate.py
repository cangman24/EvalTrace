"""Keep service failures and business regressions distinct for the r023 gate."""

import hashlib
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from eval_clauseguard_holdout import score
from investigate_clauseguard_r023 import read_gate
from verify_clauseguard_r023 import CASE, REFERENCE_COMMIT, gate_outcome


def response(answer="满 99 减 10", citations=None, status=200):
    if citations is None:
        citations = [{"title": "coupons", "section": "新客券 NEW10",
                      "document_id": "coupons_2d68704d", "chunk_id": "coupons_2d68704d_00"}]
    body = {"answer": answer, "citations": citations, "refused": False, "strategy": "single"}
    return score(SimpleNamespace(status_code=status, json=lambda: body), CASE)


class ClauseGuardGateTests(unittest.TestCase):
    def test_missing_answer_or_citation_is_a_regression(self):
        good = response()
        for candidate in (
            response(answer="满 59"),
            response(answer="满 99 减 100"),
            response(answer="满 99 减 10.5"),
            response(citations=[]),
        ):
            with self.subTest(facts=candidate["facts"]):
                verdict, _, exit_code = gate_outcome(good, candidate, good)
                self.assertEqual((verdict, exit_code), ("regression", 2))

    def test_service_errors_and_failed_controls_remain_incomplete(self):
        good = response()
        bad = response(citations=[])
        for baseline, candidate, recovery in (
            (good, response(status=503), good),
            (bad, bad, good),
            (good, bad, bad),
            (good, bad, response(answer="满 99 减 10，每账号限领 1 张")),
        ):
            with self.subTest(baseline=baseline, candidate=candidate, recovery=recovery):
                verdict, _, exit_code = gate_outcome(baseline, candidate, recovery)
                self.assertEqual((verdict, exit_code), ("incomplete", 1))

    def test_passing_candidate_exits_successfully(self):
        good = response()
        verdict, _, exit_code = gate_outcome(good, good, good)
        self.assertEqual((verdict, exit_code), ("pass", 0))


class ClauseGuardGateArtifactTests(unittest.TestCase):
    artifact = Path(__file__).resolve().parents[1] / "examples/r023/clauseguard-business-gate.json"

    def test_confirmed_regression_uses_expected_commit_and_digest(self):
        digest = hashlib.sha256(self.artifact.read_bytes()).hexdigest()
        report = read_gate(self.artifact, digest, REFERENCE_COMMIT)
        self.assertEqual(report["verdict"], "regression")

    def test_rejects_mismatched_digest_or_commit_before_replay(self):
        digest = hashlib.sha256(self.artifact.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            read_gate(self.artifact, "0" * 64, REFERENCE_COMMIT)
        with self.assertRaisesRegex(ValueError, "source commit"):
            read_gate(self.artifact, digest, "0" * 40)
