"""Check that investigation evidence cannot be overstated or reused across inputs."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import investigate_case as investigation


class InvestigationTests(unittest.TestCase):
    def setUp(self):
        self.baseline = investigation.read(ROOT / "examples/diagnosis-smoke/baseline.json")
        self.candidate = investigation.read(ROOT / "examples/diagnosis-smoke/candidate.json")

    def test_incomparable_or_nonregressing_inputs_never_reach_submission(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(investigation.subprocess, "run") as submit:
            root = Path(temp)
            baseline = root / "baseline.json"
            candidate = root / "candidate.json"
            investigation.save(baseline, self.baseline)
            for value in (self.baseline, {**self.candidate, "corpus_sha256": "changed"}):
                investigation.save(candidate, value)
                with self.assertRaises(ValueError):
                    investigation.investigate(root / "output", root, baseline, candidate)
            submit.assert_not_called()
            self.assertFalse((root / "output").exists())

    def test_changed_identity_rejected_before_submission(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(investigation.subprocess, "run") as submit:
            root = Path(temp)
            source = root / "source"
            (source / "eval/dataset").mkdir(parents=True)
            (source / "eval/dataset/rag_eval.jsonl").write_text("{}")
            baseline, candidate = root / "baseline.json", root / "candidate.json"
            investigation.save(baseline, self.baseline)
            investigation.save(candidate, self.candidate)
            output = root / "output"
            output.mkdir()
            investigation.save(output / "manifest.json", {"case_id": "different"})
            with self.assertRaisesRegex(ValueError, "different inputs"):
                investigation.investigate(output, source, baseline, candidate)
            submit.assert_not_called()

    def test_real_control_does_not_inherit_injected_regression(self):
        finding = investigation.inspect_case(self.baseline, self.candidate, "r002")
        result = {"status": "SUCCEEDED", "case_id": "r002", "rerun": {
            "experiment": {"variable": "reranker", "baseline": "lexical", "candidate": "passthrough"},
            "rankings": {"lexical": {"hit_at_1": True}, "passthrough": {"hit_at_1": True}},
        }}
        self.assertEqual(investigation.conclusion(finding, result)["verdict"],
                         "not_reproduced_under_tested_change")
        result["rerun"]["rankings"]["passthrough"]["hit_at_1"] = False
        self.assertEqual(investigation.conclusion(finding, result)["verdict"],
                         "reproduced_under_tested_change")
        result["case_id"] = "r003"
        with self.assertRaises(ValueError):
            investigation.conclusion(finding, result)


if __name__ == "__main__":
    unittest.main()
