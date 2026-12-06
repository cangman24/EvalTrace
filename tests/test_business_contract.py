"""Protect the r023 gate against contradictory answers and forged saved scores."""
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from verify_business_gate import fixture, check_scorer, verify
from evaltrace.business import check_artifact, score


class BusinessContractTests(unittest.TestCase):
    def test_correct_archived_answers_and_negative_controls(self):
        for row in check_scorer(score):
            with self.subTest(case=row["case"]):
                self.assertEqual(row["actual"], row["expected"])

    def test_report_is_rescored_instead_of_accepting_saved_passed_flags(self):
        document = fixture()
        for run in document["runs"].values():
            run["response"]["passed"] = False
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "input.json"
            path.write_text(json.dumps(document), encoding="utf-8")
            result = check_artifact(path, hashlib.sha256(path.read_bytes()).hexdigest(), document["clauseguard_commit"])
        self.assertEqual((result["verdict"], result["exit_code"]), ("regression", 2))
        self.assertTrue(result["responses"]["baseline"]["passed"])

    def test_policy_drift_and_reused_trace_ids_remain_incomplete(self):
        for scenario in ("policy", "trace", "scorer"):
            document = fixture()
            if scenario == "policy":
                document["verification"]["inputs"]["policy_sha256"] = "1" * 64
            elif scenario == "trace":
                document["runs"]["candidate"]["response"]["trace_id"] = document["runs"]["baseline"]["response"]["trace_id"]
            else:
                document["verification"]["scoring"] = {}
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as temporary:
                path = Path(temporary) / "input.json"
                path.write_text(json.dumps(document), encoding="utf-8")
                result = check_artifact(path, hashlib.sha256(path.read_bytes()).hexdigest(), document["clauseguard_commit"])
                self.assertEqual(result["exit_code"], 1)
                self.assertEqual(result["source_verification"], "unverified")

    def test_cli_matrix_and_weakened_scorers_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            report = verify(Path(temporary) / "checks")
        self.assertEqual(len(report["rejected_mutants"]), 2)

    def test_exported_clauseguard_runner_uses_the_same_strict_scoring(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "runner.py"
            subprocess.run([sys.executable, str(ROOT / "tools/export_clauseguard_pr_gate.py"),
                            "--output", str(output)], cwd=ROOT, check=True, timeout=20)
            exported = runpy.run_path(str(output))
            for row in check_scorer(exported["score"]):
                with self.subTest(case=row["case"]):
                    self.assertEqual(row["actual"], row["expected"])


if __name__ == "__main__":
    unittest.main()
