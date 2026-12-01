"""Keep service failures and business regressions distinct for the r023 gate."""

from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from eval_clauseguard_holdout import score
from verify_clauseguard_r023 import CASE, gate_outcome


def response(answer="满 99 减 10", citations=None, status=200):
    if citations is None:
        citations = [{"title": "coupons", "section": "新客券 NEW10"}]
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
