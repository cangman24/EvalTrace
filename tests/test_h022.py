"""Guard the evidence boundaries of one known offline development failure."""
import copy
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from investigate_h022 import assess


class H022Tests(unittest.TestCase):
    def test_presence_contract_rejects_missing_statement_and_wrong_policy(self):
        protocol = json.loads((ROOT / "examples/h022/protocol.json").read_text(encoding="utf-8"))
        good = {"answer": protocol["required_statement"], "refused": False,
                "citations": [{"clause_id": "EXC-003", "policy_version": "2026-12-v1"}]}

        def check(body):
            return assess(SimpleNamespace(status_code=200, headers={}, json=lambda: body), protocol)["passed"]

        self.assertTrue(check(good))
        for field in ("statement", "policy", "error", "proposal"):
            body = copy.deepcopy(good)
            if field == "statement":
                body["answer"] = "已提交报销申请。"
            elif field == "policy":
                body["citations"][0]["policy_version"] = "outdated"
            elif field == "error":
                body["error_code"] = "failed"
            else:
                body["pending_action"] = {"tool": "submit"}
            with self.subTest(field=field):
                self.assertFalse(check(body))

    def test_archived_replay_preserves_inputs_and_supports_only_the_tested_change(self):
        before, repaired = [json.loads((ROOT / "examples/h022" / name).read_text(encoding="utf-8"))
                            for name in ("before.json", "repaired.json")]
        self.assertEqual(before["inputs"], repaired["inputs"])
        self.assertEqual(before["environment"], repaired["environment"])
        digest = hashlib.sha256((ROOT / "tools/investigate_h022.py").read_text(encoding="utf-8").encode()).hexdigest()
        traces = []
        for report in (before, repaired):
            self.assertEqual(report["investigator_sha256"], digest)
            self.assertTrue(report["restoration_matches"])
            self.assertEqual(report["verification"]["model_api_requests"], 0)
            self.assertFalse(report["verification"]["human_efficiency_measured"])
            traces.extend(run["response"]["trace_id"] for run in report["runs"].values())
        self.assertEqual(len(set(traces)), 6)
        self.assertEqual([r["response"]["passed"] for r in before["runs"].values()], [False, True, False])
        self.assertTrue(all(r["response"]["passed"] for r in repaired["runs"].values()))
        self.assertEqual(before["supported_stage"], "retrieval")
        self.assertTrue(before["query_change_supported"])
        self.assertIsNone(repaired["supported_stage"])
        self.assertFalse(repaired["query_change_supported"])
        trace = before["runs"]["baseline"]["trace"]
        self.assertEqual(trace["full_bm25"].index("EXC-003") + 1, 12)
        self.assertTrue(trace["indexed_target"])
        self.assertTrue(all("EXC-003" not in call["clauses"] for call in trace["retrieval"]))


if __name__ == "__main__":
    unittest.main()
