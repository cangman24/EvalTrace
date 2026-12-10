import asyncio
import copy
import hashlib
import json
from pathlib import Path
import unittest

from evaltrace.protocol import diagnose, digest, evidence

ROOT = Path(__file__).resolve().parents[1]


class GenerationContextTests(unittest.TestCase):
    def setUp(self):
        self.folder = ROOT / "examples/generation-context"
        self.document = json.loads((self.folder / "regression-bundle.json").read_text(encoding="utf-8"))

    def relink(self, document):
        document["evidence"] = [evidence("generation_context", {
            "baseline_digest": digest(document["baseline"]),
            "candidate_digest": digest(document["candidate"])})]

    def claim(self, document):
        return diagnose(document)["claims"][0]

    def test_archive_links_to_three_actual_distinct_observations(self):
        packets = [json.loads((self.folder / (label + ".json")).read_text(encoding="utf-8"))
                   for label in ("baseline", "regressed", "repaired")]
        traces = []
        for packet in packets:
            run = packet["run"]
            case = run["cases"][0]
            raw = packet["raw_observation"]
            traces.append(raw["response"]["trace_id"])
            self.assertEqual(case["trace_id"], traces[-1])
            self.assertEqual([c["chunk_id"] for c in case["generation_context"]["chunks"]],
                             [c["chunk_id"] for c in raw["response"]["body"]["citations"]])
            self.assertEqual(raw["response"]["body"]["token_usage"]["total_tokens"], 0)
            self.assertEqual(digest(packet["runtime"]), run["pipeline"]["config"]["runtime_sha256"])
            for field, filename in (("collector_sha256", "capture_generation_context.py"),
                                    ("observer_sha256", "investigate_h022.py")):
                source = self.folder / "collector-v1.txt" if field == "collector_sha256" else ROOT / "tools" / filename
                self.assertEqual(packet[field], hashlib.sha256(source.read_text(encoding="utf-8").encode()).hexdigest())
        self.assertEqual(len(set(traces)), 3)
        self.assertEqual(self.document["baseline"], packets[0]["run"])
        self.assertEqual(self.document["candidate"], packets[1]["run"])

    def test_observed_regression_and_repair_do_not_claim_original_cause(self):
        finding = self.claim(self.document)
        self.assertEqual((finding["verdict"], finding["stage"]), ("regression", "context_assembly"))
        self.assertIsNone(finding["cause"])
        self.assertTrue(finding["evidence_ids"])
        repaired = json.loads((self.folder / "repair-bundle.json").read_text(encoding="utf-8"))
        self.assertEqual(self.claim(repaired)["verdict"], "improvement")

    def test_missing_observation_is_not_an_observed_empty_context(self):
        for mode in ("missing", "empty"):
            document = copy.deepcopy(self.document)
            case = document["candidate"]["cases"][0]
            if mode == "missing":
                case.pop("generation_context")
            else:
                case["generation_context"]["chunks"] = []
            self.relink(document)
            finding = self.claim(document)
            self.assertEqual(finding["stage"], None if mode == "missing" else "context_assembly")
            if mode == "missing":
                self.assertEqual(finding["verdict"], "insufficient_evidence")

    def test_context_present_does_not_imply_answer_correctness(self):
        document = copy.deepcopy(self.document)
        case = document["candidate"]["cases"][0]
        case["generation_context"]["chunks"] = case["reranked_chunks"]
        case["answer"] = "wrong answer deliberately ignored by this metric"
        self.relink(document)
        self.assertEqual(self.claim(document)["verdict"], "unchanged")
        self.assertIsNone(self.claim(document)["stage"])

    def test_misbound_duplicate_unknown_and_wrong_content_chunks_abstain(self):
        for mode in ("trace", "query", "run", "duplicate", "content", "version", "unobserved_boundary", "gold"):
            document = copy.deepcopy(self.document)
            case = document["candidate"]["cases"][0]
            context = case["generation_context"]
            if mode in {"trace", "query", "run"}:
                context[{"trace": "trace_id", "query": "query", "run": "run_id"}[mode]] = "unrelated"
            elif mode == "duplicate":
                context["chunks"].append(copy.deepcopy(context["chunks"][0]))
            elif mode == "content":
                context["chunks"][0]["content_sha256"] = "0" * 64
            elif mode == "version":
                context["chunks"][0]["policy_version"] = "old"
            elif mode == "gold":
                case["gold_chunks"] = []
            else:
                context["boundary"] = "inferred_from_answer"
            self.relink(document)
            with self.subTest(mode=mode):
                finding = self.claim(document)
                self.assertEqual(finding["verdict"], "insufficient_evidence")
                self.assertIsNone(finding["stage"])

    def test_unlinked_records_incomparable_inputs_and_rank_loss_do_not_blame_context(self):
        document = copy.deepcopy(self.document)
        document["evidence"] = []
        self.assertIsNone(self.claim(document)["stage"])
        document = copy.deepcopy(self.document)
        document["candidate"]["corpus_sha256"] = "different"
        self.assertFalse(diagnose(document)["comparable"])
        document = copy.deepcopy(self.document)
        case = document["candidate"]["cases"][0]
        case["reranked_chunks"] = [c for c in case["reranked_chunks"] if c not in case["gold_chunks"]]
        self.relink(document)
        self.assertEqual(self.claim(document)["verdict"], "regression")
        self.assertIsNone(self.claim(document)["stage"])

    def test_both_offline_investigator_strategies_accept_only_supported_stage(self):
        from evaltrace.investigator import investigate
        for strategy in ("single_prompt", "multi_step"):
            report = asyncio.run(investigate(self.document, strategy))
            self.assertIsNone(report["execution"]["error"])
            self.assertEqual(report["execution"]["api_requests"], 0)
            self.assertEqual(report["final_output"]["claims"][0]["stage"], "context_assembly")
