import hashlib
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ContextPrimaryTests(unittest.TestCase):
    def test_repair_keeps_original_failure_and_binds_new_responses(self):
        folder = ROOT / "examples/context-primary"
        for label in ("v1", "v2"):
            summary = json.loads((folder / label / "summary.json").read_text(encoding="utf-8"))
            raw = (folder / label / "candidate.json").read_bytes()
            self.assertEqual(summary["candidate_sha256"], hashlib.sha256(raw).hexdigest())
            report = json.loads(raw)
            self.assertEqual(summary["candidate_commit"], report["source_commit"])
            self.assertEqual(summary["gains"], ["n03"])
            self.assertEqual(summary["regressions"], [])
            self.assertEqual(summary["remaining_failures"], ["p05", "p06", "p07"])
            script = folder / "runner-v1.txt" if label == "v1" else ROOT / "tools/replay_h022_context.py"
            self.assertEqual(summary["runner_sha256"], hashlib.sha256(script.read_text(encoding="utf-8").encode()).hexdigest())
        self.assertEqual(summary["verification"]["new_api_post_attempts"], 16)
        self.assertEqual(summary["verification"]["archived_api_responses_reused"], 16)
        old = json.loads((ROOT / "examples/h022-probe-v1/summary.json").read_text(encoding="utf-8"))
        self.assertEqual(old["regressions"], ["n03"])
        h022 = json.loads((folder / "h022.json").read_text(encoding="utf-8"))
        self.assertTrue(all(run["response"]["passed"] for run in h022["runs"].values()))
