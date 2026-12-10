import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from probe_h022 import summarize


class IntegratedContextTests(unittest.TestCase):
    def test_integration_reuses_history_without_claiming_new_data_or_hiding_failures(self):
        folder = ROOT / "examples/integrated-context"
        summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
        reports = {}
        for key, artifact in summary["artifacts"].items():
            raw = (folder / artifact["file"]).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), artifact["sha256"])
            reports[key] = json.loads(raw)
        suite = json.loads((ROOT / "examples/h022-probe-v1/cases.json").read_text(encoding="utf-8"))
        actual = summarize(suite, reports["baseline"], reports["candidate"])
        for key, value in actual.items():
            self.assertEqual(summary[key], value, key)
        self.assertEqual(summary["source_commit"], "f99adefa86e40a6974dfabddb1f4a47319ba8862")
        self.assertEqual(actual["gains"], [])
        self.assertEqual(actual["regressions"], [])
        self.assertEqual(actual["remaining_failures"], ["p05", "p06", "p07"])
        self.assertEqual(summary["current_round"]["new_probe_api_responses"], 16)
        self.assertEqual(summary["current_round"]["new_h022_api_responses"], 3)
        self.assertTrue(all(run["response"]["passed"] for run in reports["h022"]["runs"].values()))
