import hashlib
import json
from pathlib import Path
import unittest

from evaltrace.protocol import diagnose

ROOT = Path(__file__).resolve().parents[1]


class ContextReuseTests(unittest.TestCase):
    def load(self, filename):
        return json.loads((ROOT / "examples/context-reuse" / filename).read_text(encoding="utf-8"))

    def test_real_upstream_loss_does_not_acquire_a_context_stage(self):
        failed, repaired = self.load("failed.json"), self.load("repaired.json")
        self.assertFalse(failed["raw_observation"]["response"]["passed"])
        self.assertTrue(repaired["raw_observation"]["response"]["passed"])
        trace = failed["raw_observation"]["trace"]
        self.assertIn("EXC-003", trace["retrieval"][0]["clauses"])
        self.assertNotIn("EXC-003", trace["reranking"][0]["output"])
        failed_case = failed["run"]["cases"][0]
        self.assertEqual(failed_case["post_rerank"][0], failed_case["gold_doc_ids"][0])
        self.assertFalse(any(c in failed_case["generation_context"]["chunks"] for c in failed_case["gold_chunks"]))
        document = self.load("healthy-reference-bundle.json")
        report = diagnose(document)
        self.assertEqual(report, self.load("healthy-reference-report.json"))
        claim = report["claims"][0]
        self.assertEqual(claim["verdict"], "regression")
        self.assertIsNone(claim["stage"])
        self.assertIsNone(claim["cause"])
        recovery = diagnose(self.load("recovery-bundle.json"))
        self.assertEqual(recovery["claims"][0]["verdict"], "improvement")

    def test_reused_collector_and_protocol_bind_to_two_distinct_requests(self):
        failed, repaired = self.load("failed.json"), self.load("repaired.json")
        digest = hashlib.sha256((ROOT / "examples/context-reuse/collector-v2.txt").read_text(encoding="utf-8").encode()).hexdigest()
        for packet in (failed, repaired):
            self.assertEqual(packet["collector_sha256"], digest)
            self.assertEqual(packet["run"]["cases"][0]["case_id"], "p06")
            self.assertEqual(packet["raw_observation"]["response"]["body"]["token_usage"]["total_tokens"], 0)
        self.assertNotEqual(failed["run"]["cases"][0]["trace_id"], repaired["run"]["cases"][0]["trace_id"])
        recovery = self.load("recovery-bundle.json")
        self.assertEqual(recovery["baseline"], failed["run"])
        self.assertEqual(recovery["candidate"], repaired["run"])

    def test_mixing_different_cases_is_incomparable(self):
        document = self.load("recovery-bundle.json")
        unrelated = json.loads((ROOT / "examples/generation-context/baseline.json").read_text(encoding="utf-8"))
        document["baseline"] = unrelated["run"]
        report = diagnose(document)
        self.assertFalse(report["comparable"])
        self.assertEqual(report["claims"], [])
