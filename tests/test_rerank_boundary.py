import asyncio
import copy
import hashlib
import json
from pathlib import Path
import unittest

from evaltrace.protocol import diagnose, digest, evidence

ROOT = Path(__file__).resolve().parents[1]


class RerankBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.folder = ROOT / "examples/rerank-boundary"
        self.document = json.loads((self.folder / "healthy-reference-bundle.json").read_text(encoding="utf-8"))

    def relink(self, document):
        document["evidence"] = [evidence(kind, {"baseline_digest": digest(document["baseline"]),
                                               "candidate_digest": digest(document["candidate"])})
                                for kind in ("generation_context", "rerank_boundary")]

    def claim(self, document):
        return diagnose(document)["claims"][0]

    def test_real_call_boundary_upgrades_stage_but_not_cause(self):
        report = diagnose(self.document)
        self.assertEqual(report, json.loads((self.folder / "healthy-reference-report.json").read_text(encoding="utf-8")))
        claim = report["claims"][0]
        self.assertEqual(claim["stage"], "reranking")
        self.assertIsNone(claim["cause"])
        self.assertEqual(len(claim["evidence_ids"]), 2)
        traces = []
        for label, side in (("failed", "candidate"), ("repaired", "baseline")):
            packet = json.loads((self.folder / (label + ".json")).read_text(encoding="utf-8"))
            self.assertEqual(packet["run"], self.document[side])
            case = packet["run"]["cases"][0]
            call = case["rerank_observation"]
            raw = packet["raw_observation"]["trace"]["reranking"][0]
            self.assertEqual(call["ranking_query"], raw["query"])
            self.assertEqual([c["clause_id"] for c in call["input_chunks"]], raw["input"])
            self.assertEqual([c["clause_id"] for c in call["output_chunks"]], raw["output"])
            self.assertEqual(packet["collector_sha256"], hashlib.sha256((ROOT / "tools/capture_generation_context.py").read_text(encoding="utf-8").encode()).hexdigest())
            traces.append(case["trace_id"])
        self.assertEqual(len(set(traces)), 2)

    def test_missing_inputs_or_record_preserve_outcome_without_stage(self):
        for mode in ("observation", "input", "record", "unlinked"):
            document = copy.deepcopy(self.document)
            case = document["candidate"]["cases"][0]
            if mode == "observation":
                case.pop("rerank_observation")
            elif mode == "input":
                case["rerank_observation"].pop("input_chunks")
            self.relink(document)
            if mode == "record":
                document["evidence"].pop()
            elif mode == "unlinked":
                document["evidence"][1] = evidence("rerank_boundary", {"baseline_digest": "foreign"})
            with self.subTest(mode=mode):
                claim = self.claim(document)
                self.assertEqual(claim["verdict"], "regression")
                self.assertIsNone(claim["stage"])

    def test_bad_request_or_chunk_identity_never_upgrades_stage(self):
        for mode in ("trace", "query", "run", "call", "ranking_query", "content", "version", "duplicate", "budget", "output", "not_in_input"):
            document = copy.deepcopy(self.document)
            call = document["candidate"]["cases"][0]["rerank_observation"]
            if mode in {"trace", "query", "run", "call"}:
                call[{"trace": "trace_id", "query": "query", "run": "run_id", "call": "call_id"}[mode]] = "foreign"
            elif mode == "ranking_query":
                call["ranking_query"] = ""
            elif mode == "content":
                call["input_chunks"][0]["content_sha256"] = "0" * 64
            elif mode == "version":
                call["input_chunks"][0]["policy_version"] = "foreign"
            elif mode == "duplicate":
                call["input_chunks"].append(copy.deepcopy(call["input_chunks"][0]))
            elif mode == "budget":
                call["top_n"] = 1
            elif mode == "not_in_input":
                call["input_chunks"] = [c for c in call["input_chunks"] if c != call["output_chunks"][0]]
            else:
                call["output_chunks"].reverse()
            self.relink(document)
            with self.subTest(mode=mode):
                self.assertIsNone(self.claim(document)["stage"])

    def test_target_missing_from_input_does_not_blame_rerank(self):
        document = copy.deepcopy(self.document)
        case = document["candidate"]["cases"][0]
        case["rerank_observation"]["input_chunks"] = [c for c in case["rerank_observation"]["input_chunks"] if c not in case["gold_chunks"]]
        self.relink(document)
        self.assertIsNone(self.claim(document)["stage"])

    def test_constructed_context_loss_still_uses_context_stage(self):
        document = copy.deepcopy(self.document)
        case = document["candidate"]["cases"][0]
        call = case["rerank_observation"]
        call["output_chunks"] = copy.deepcopy(call["input_chunks"])
        call["top_n"] = len(call["input_chunks"])
        case["reranked_chunks"] = copy.deepcopy(call["output_chunks"])
        self.relink(document)
        self.assertEqual(self.claim(document)["stage"], "context_assembly")

    def test_legacy_profile_and_different_corpus_do_not_gain_new_claims(self):
        document = copy.deepcopy(self.document)
        document["protocol_version"] = "1.1"
        self.assertIsNone(self.claim(document)["stage"])
        document = copy.deepcopy(self.document)
        document["candidate"]["corpus_sha256"] = "changed"
        self.assertFalse(diagnose(document)["comparable"])

    def test_both_offline_strategies_use_bound_evidence(self):
        from evaltrace.investigator import investigate
        for strategy in ("single_prompt", "multi_step"):
            report = asyncio.run(investigate(self.document, strategy))
            self.assertIsNone(report["execution"]["error"])
            self.assertEqual(report["execution"]["api_requests"], 0)
            claim = report["final_output"]["claims"][0]
            self.assertEqual(claim["stage"], "reranking")
            self.assertEqual(len(claim["evidence_ids"]), 2)

    def test_model_can_report_observed_loss_without_inventing_a_stage(self):
        from evaltrace.investigator import investigate
        for profile in ("1.1", "1.2"):
            document = copy.deepcopy(self.document)
            document["protocol_version"] = profile
            document["candidate"]["cases"][0].pop("rerank_observation")
            self.relink(document)
            for strategy in ("single_prompt", "multi_step"):
                report = asyncio.run(investigate(document, strategy))
                self.assertIsNone(report["execution"]["error"])
                claim = report["final_output"]["claims"][0]
                self.assertEqual(claim["verdict"], "regression")
                self.assertIsNone(claim["stage"])
                self.assertIsNone(claim["cause"])
