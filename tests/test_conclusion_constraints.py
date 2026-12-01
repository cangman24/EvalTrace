"""Reject unsupported stage claims even after both evidence tools were called."""
import asyncio
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import benchmark_diagnosis as bench
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel


class ConclusionConstraintTests(unittest.TestCase):
    def setUp(self):
        directory = Path(__file__).resolve().parents[1] / "examples/diagnosis15"
        read = lambda name: json.loads((directory / name).read_text(encoding="utf-8"))
        self.left = {case["case_id"]: case for case in read("baseline.json")["cases"]}
        self.right = {case["case_id"]: case for case in read("candidate.json")["cases"]}
        self.trace = {"baseline": self.left["r015"], "candidate": self.right["r015"]}

    def driver(self, claim, persistent=False):
        answers = 0

        def respond(messages, info):
            nonlocal answers
            response = bench.offline_model(messages, info)
            part = response.parts[0]
            if part.tool_name == info.output_tools[0].name:
                answers += 1
                if persistent or answers == 1:
                    return ModelResponse(parts=[ToolCallPart(part.tool_name, {"diagnosis": claim})])
            return response
        return FunctionModel(respond)

    def test_unsupported_claims_corrected_with_visible_rejection(self):
        for claim in ("retrieval", "reranking", "no_regression"):
            for strategy in ("single_prompt", "multi_step"):
                with self.subTest(claim=claim, strategy=strategy):
                    result = asyncio.run(bench.run_model(
                        self.driver(claim), strategy, "r015", self.trace, True
                    ))
                    self.assertEqual(result["prediction"], "unresolved")
                    self.assertEqual(result["rejected_conclusions"][0]["diagnosis"], claim)
                    self.assertEqual(len(result["rejected_conclusions"]), 1)
                    self.assertEqual(result["model_requests"], 2 if strategy == "single_prompt" else 4)

    def test_persistent_bad_claim_fails_within_budget(self):
        for strategy in ("single_prompt", "multi_step"):
            result = asyncio.run(bench.run_model(
                self.driver("retrieval", persistent=True), strategy, "r015", self.trace, False
            ))
            self.assertIsNone(result["prediction"])
            self.assertIsNotNone(result["error"])
            self.assertEqual(len(result["rejected_conclusions"]), 2)
            self.assertLessEqual(result["model_requests"], 2 if strategy == "single_prompt" else 5)

    def test_supported_regression_keeps_original_request_count(self):
        for case_id, expected in (("r005", "retrieval"), ("r011", "reranking")):
            trace = {"baseline": self.left[case_id], "candidate": self.right[case_id]}
            for strategy in ("single_prompt", "multi_step"):
                result = asyncio.run(bench.run_model(
                    FunctionModel(bench.offline_model), strategy, case_id, trace, True
                ))
                self.assertEqual(result["prediction"], expected)
                self.assertEqual(result["rejected_conclusions"], [])
                self.assertEqual(result["model_requests"], 1 if strategy == "single_prompt" else 3)


if __name__ == "__main__":
    unittest.main()
