"""Keep the first negative probe result, its denominator and its evidence linkage."""
import copy
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from probe_h022 import summarize
from investigate_h022 import assess


class H022ProbeTests(unittest.TestCase):
    def setUp(self):
        self.directory = ROOT / "examples/h022-probe-v1"
        self.suite = json.loads((self.directory / "cases.json").read_text(encoding="utf-8"))
        self.before, self.after = [json.loads((self.directory / name).read_text(encoding="utf-8"))
                                   for name in ("baseline.json", "candidate.json")]

    def test_first_run_is_bound_to_all_cases_and_retains_the_neighbor_regression(self):
        archived = json.loads((self.directory / "summary.json").read_text(encoding="utf-8"))
        rescored = summarize(self.suite, self.before, self.after)
        for key, value in rescored.items():
            self.assertEqual(value, archived[key], key)
        self.assertEqual(rescored["regressions"], ["n03"])
        self.assertEqual(rescored["decision"], "stop_and_review")
        self.assertEqual(rescored["gains"], ["p01", "p02"])
        self.assertEqual(rescored["verification"]["completed_api_responses"], 32)
        for label in ("baseline", "candidate"):
            artifact = archived["artifacts"][label]
            self.assertEqual(artifact["sha256"], hashlib.sha256((self.directory / artifact["file"]).read_bytes()).hexdigest())
            self.assertEqual(artifact["source_commit"], self.suite[label + "_revision"])
        self.assertEqual(archived["suite_sha256"], hashlib.sha256((self.directory / "cases.json").read_bytes()).hexdigest())
        for field, filename in (("runner_sha256", "probe_h022.py"), ("observer_sha256", "investigate_h022.py")):
            self.assertEqual(archived[field], hashlib.sha256((ROOT / "tools" / filename).read_text(encoding="utf-8").encode()).hexdigest())
        for case, row in zip(self.suite["cases"], self.after["rows"]):
            self.assertEqual(row["normalized_query"].endswith(" 审批通过 支付流程"), case["expected_added_terms"])
        for report in (self.before, self.after):
            for case, row in zip(self.suite["cases"], report["rows"]):
                observed = row["observation"]
                response = observed["response"]
                body = response["body"]
                assessed = assess(SimpleNamespace(status_code=response["status"], headers={}, json=lambda: body),
                                  {**case, "policy_version": self.suite["policy_version"]})
                expected = {tuple(chunk[key] for key in ("document_id", "chunk_id", "clause_id", "policy_version"))
                            for chunk in observed["trace"]["indexed_target"]}
                cited = any(tuple(citation.get(key) for key in ("document_id", "chunk_id", "clause_id", "policy_version")) in expected
                            for citation in body["citations"])
                self.assertEqual(assessed["passed"] and cited, row["passed"], row["id"])

    def test_missing_cases_changed_inputs_and_duplicate_trace_ids_are_rejected(self):
        for variant in ("missing", "inputs", "duplicate_trace"):
            after = copy.deepcopy(self.after)
            if variant == "missing":
                after["rows"].pop()
            elif variant == "inputs":
                after["inputs"]["dependency_lock_sha256"] = "changed"
            else:
                after["rows"][0]["observation"]["response"]["trace_id"] = self.before["rows"][0]["observation"]["response"]["trace_id"]
            with self.subTest(variant=variant), self.assertRaises(ValueError):
                summarize(self.suite, self.before, after)

    def test_execution_failure_stays_in_denominator_and_cannot_be_reported_as_complete(self):
        after = copy.deepcopy(self.after)
        after["rows"][0].pop("observation")
        after["rows"][0].update(passed=False, error={"type": "TestError"})
        after["execution"]["execution_errors"] = 1
        after["execution"]["completed_api_responses"] = 15
        summary = summarize(self.suite, self.before, after)
        self.assertEqual(sum(group["total"] for group in summary["groups"].values()), 16)
        self.assertEqual(summary["status"], "incomplete")
        self.assertEqual(summary["verification"]["completed_api_responses"], 31)

    def test_followup_locates_loss_after_reranking_without_changing_business_behavior(self):
        report = json.loads((self.directory / "n03-followup.json").read_text(encoding="utf-8"))
        self.assertEqual(report["inputs"], self.after["inputs"])
        self.assertEqual(report["inspector_sha256"], hashlib.sha256((ROOT / "tools/inspect_h022_neighbor.py").read_text(encoding="utf-8").encode()).hexdigest())
        self.assertEqual(report["source_commit"], self.suite["candidate_revision"])
        expansion, = report["expansion"]
        self.assertIn("INV-003", expansion["input"])
        self.assertNotIn("INV-003", expansion["output"])
        self.assertEqual(report["generation_input"], [expansion["output"]])
        self.assertFalse(report["verification"]["business_behavior_modified"])
        trace = report["observation"]["response"]["trace_id"]
        primary_traces = {row["observation"]["response"]["trace_id"]
                          for run in (self.before, self.after) for row in run["rows"]}
        self.assertNotIn(trace, primary_traces)


if __name__ == "__main__":
    unittest.main()
