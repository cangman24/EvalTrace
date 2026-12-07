"""Keep the live travel contract strict and its portable export equivalent."""
import copy
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from travel_hotel_case import CASE, score


class TravelGateTests(unittest.TestCase):
    def test_archived_investigation_binds_the_original_gate_bytes(self):
        evidence = ROOT / "examples/travel-t006"
        raw = (evidence / "red-gate.json").read_bytes()
        investigation = json.loads((evidence / "red-investigation.json").read_text(encoding="utf-8"))
        self.assertEqual(hashlib.sha256(raw).hexdigest(), investigation["gate_report_sha256"])
        self.assertEqual(json.loads(raw)["revisions"], investigation["replay"]["revisions"])

    def response(self):
        return {"answer": CASE["answer"], "citations": copy.deepcopy(CASE["citations"]),
                "refused": False, "strategy": "multi", "pending_action": None, "error_code": None}

    def check(self, body):
        return score(SimpleNamespace(status_code=200, headers={"x-trace-id": "test"}, json=lambda: body), CASE)

    def test_full_answer_and_exact_policy_versions_are_required(self):
        self.assertTrue(self.check(self.response())["passed"])
        variants = []
        for answer in (CASE["answer"].replace("可申请1000元", "可申请1200元"),
                       "不是可申请1000元，自付200元。", CASE["answer"] + "实际应当全额报销。"):
            row = self.response()
            row["answer"] = answer
            variants.append(row)
        for key, value in (("policy_version", "old"), ("chunk_id", "unrelated")):
            row = self.response()
            row["citations"][0][key] = value
            variants.append(row)
        for key, value in (("pending_action", {"tool": "submit"}), ("error_code", "failed")):
            row = self.response()
            row[key] = value
            variants.append(row)
        for row in variants:
            with self.subTest(row=row):
                self.assertFalse(self.check(row)["passed"])

    def test_exported_runner_scores_and_binds_the_report_to_itself(self):
        with tempfile.TemporaryDirectory() as directory:
            runner = Path(directory) / "runner.py"
            subprocess.run([sys.executable, str(ROOT / "tools/export_clauseguard_pr_gate.py"),
                            "--case", "travel-hotel", "--output", str(runner)], check=True, timeout=20)
            exported = runpy.run_path(str(runner))
            good, bad = self.response(), self.response()
            bad["answer"] = "可申请1200元，自付0元"
            responses = {}
            for name, body in (("baseline", good), ("candidate", bad)):
                responses[name] = exported["score"](SimpleNamespace(
                    status_code=200, headers={"x-trace-id": name}, json=lambda body=body: body), CASE)
            document = {"case": CASE, "revisions": {"baseline": "a", "candidate": "b"},
                        "pull_request": {"repository": "test/ClauseGuard", "number": 1},
                        "threshold_route_enabled": False, "verdict": "regression", "exit_code": 2,
                        "runner_sha256": hashlib.sha256(runner.read_bytes()).hexdigest(), "responses": responses}
            path = Path(directory) / "gate.json"
            for field in ("valid", "runner_sha256", "passed"):
                row = copy.deepcopy(document)
                if field == "runner_sha256":
                    row[field] = "0" * 64
                if field == "passed":
                    row["responses"]["baseline"]["passed"] = False
                path.write_text(json.dumps(row), encoding="utf-8")
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                with self.subTest(field=field):
                    if field == "valid":
                        exported["read_regression"](path, digest, row["pull_request"], row["revisions"])
                    else:
                        with self.assertRaises(ValueError):
                            exported["read_regression"](path, digest, row["pull_request"], row["revisions"])
