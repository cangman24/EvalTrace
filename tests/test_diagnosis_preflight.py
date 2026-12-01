"""Prevent no-regression cases from generating model diagnoses or API charges."""
import asyncio
import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import benchmark_diagnosis as benchmark


class DiagnosisPreflightTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1] / "examples"
        self.baseline = json.loads((root / "diagnosis-smoke/baseline.json").read_text(encoding="utf-8"))
        self.candidate = json.loads((root / "diagnosis-smoke/candidate.json").read_text(encoding="utf-8"))
        self.labels = json.loads((root / "diagnosis-smoke-labels.json").read_text(encoding="utf-8"))

    def test_preflight_blocks_r003_false_alarm_and_r004_incomplete_evidence(self):
        # A model that wrongly calls everything a retrieval regression must never see r003/r004.
        response = {"prediction": "retrieval", "model_requests": 1, "tool_calls": []}
        with patch.object(benchmark, "run_model", new_callable=AsyncMock, return_value=response) as model:
            report = asyncio.run(benchmark.evaluate(self.baseline, self.candidate, self.labels))
        self.assertEqual([call.args[2] for call in model.await_args_list],
                         ["r001", "r001", "r002", "r002"])
        cases = {case["case_id"]: case for case in report["cases"]}
        for case_id, reason, expected in (
            ("r003", "no_hit_at_1_regression", "no_regression"),
            ("r004", "evidence_preflight", "insufficient_evidence"),
        ):
            for strategy in ("single_prompt", "multi_step"):
                result = cases[case_id]["strategies"][strategy]
                self.assertEqual(result["prediction"], expected)
                self.assertEqual(result["skipped"], reason)
                self.assertEqual(result["model_requests"], 0)
                self.assertEqual(result["input_tokens"], 0)
                self.assertEqual(result["output_tokens"], 0)

    def test_hit_at_1_gate_allows_lower_gold_rank_to_change(self):
        row = next(case for case in self.baseline["cases"] if case["case_id"] == "r002")
        candidate = copy.deepcopy(self.baseline)
        changed = next(case for case in candidate["cases"] if case["case_id"] == "r002")
        self.assertEqual(row["post_rerank"][0], "shipping")
        changed["post_rerank"] = ["shipping", "coupons"]
        with patch.object(benchmark, "run_model", new_callable=AsyncMock) as model:
            report = asyncio.run(benchmark.evaluate(self.baseline, candidate, {"r002": "no_regression"}))
        model.assert_not_awaited()
        self.assertEqual(report["cases"][0]["strategies"]["multi_step"]["prediction"], "no_regression")

    def test_real_regressions_still_reach_model_strategies(self):
        report = asyncio.run(benchmark.evaluate(self.baseline, self.candidate, self.labels))
        self.assertEqual(report["correct"], {"fixed_rule": 4, "single_prompt": 4, "multi_step": 4})
        for case in report["cases"][:2]:
            self.assertEqual(case["strategies"]["single_prompt"]["model_requests"], 1)
            self.assertEqual(case["strategies"]["multi_step"]["model_requests"], 3)


if __name__ == "__main__":
    unittest.main()
