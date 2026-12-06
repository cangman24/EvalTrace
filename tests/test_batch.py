import copy
import unittest

from evaltrace.batch import compare_runs


class BatchComparisonTests(unittest.TestCase):
    def setUp(self):
        self.baseline = {
            "run_id": "baseline",
            "origin": "observed",
            "dataset_sha256": "dataset",
            "corpus_sha256": "corpus",
            "pipeline": {"reranker": "lexical"},
            "cases": [
                {
                    "case_id": "r001",
                    "query": "return policy",
                    "gold_doc_ids": ["policy"],
                    "pre_rerank": ["faq", "policy"],
                    "post_rerank": ["policy", "faq"],
                    "pre_rerank_chunks": [
                        {"chunk_id": "faq-1", "doc_id": "faq"},
                        {"chunk_id": "policy-1", "doc_id": "policy"},
                    ],
                }
            ],
        }
        self.candidate = copy.deepcopy(self.baseline)
        self.case = self.candidate["cases"][0]

    def test_rerank_loss_with_same_ordered_chunks(self):
        self.case["post_rerank"].reverse()
        report = compare_runs(self.baseline, self.candidate)
        self.assertEqual(report["counts"]["regression"], 1)
        self.assertEqual(report["findings"][0]["stage"], "reranking")

    def test_same_documents_different_chunks_leave_stage_unresolved(self):
        self.case["post_rerank"].reverse()
        self.case["pre_rerank_chunks"][1]["chunk_id"] = "policy-2"
        self.assertIsNone(compare_runs(self.baseline, self.candidate)["findings"][0]["stage"])

    def test_retrieval_loss(self):
        for field in ("pre_rerank", "post_rerank"):
            self.case[field].remove("policy")
        self.case["pre_rerank_chunks"].pop()
        self.assertEqual(compare_runs(self.baseline, self.candidate)["findings"][0]["stage"], "retrieval")

    def test_config_drift_requires_explicit_allowance(self):
        self.candidate["pipeline"]["reranker"] = "new-reranker"
        report = compare_runs(self.baseline, self.candidate)
        self.assertFalse(report["comparable"])
        self.assertIsNone(report["counts"])
        report = compare_runs(self.baseline, self.candidate, allowed_changes=["reranker"])
        self.assertTrue(report["comparable"])
        self.assertTrue(report["differences"][0]["allowed"])

    def test_corpus_change_blocks_comparison(self):
        self.candidate["corpus_sha256"] = "changed"
        self.assertFalse(compare_runs(self.baseline, self.candidate)["comparable"])

    def test_missing_or_inconsistent_chunk_evidence(self):
        self.case["pre_rerank_chunks"].pop()
        report = compare_runs(self.baseline, self.candidate)
        self.assertEqual(report["counts"]["insufficient_evidence"], 1)
        self.assertEqual(report["findings"][0]["reason"], "inconsistent_trace")

    def test_duplicate_case_ids_rejected(self):
        self.candidate["cases"].append(self.case)
        with self.assertRaisesRegex(ValueError, "Duplicate case_id"):
            compare_runs(self.baseline, self.candidate)


if __name__ == "__main__":
    unittest.main()
