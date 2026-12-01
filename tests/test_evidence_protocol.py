"""Regression checks for unsupported causal claims and evidence tampering."""
import asyncio
import copy
import inspect
from pathlib import Path
import sys
import unittest

from evaltrace.protocol import bundle, diagnose, digest, evidence
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from m2_adapters import DOCUMENTS, descending, sqlite_run


def sample(component="config"):
    before = {"config": "descending", "code": digest(inspect.getsource(descending)),
              "model": {"shipping": 2, "remote": 3, "coupon": 1}, "index": sorted(DOCUMENTS)}
    after = copy.deepcopy(before)
    after[component] = "ascending" if component == "config" else {"shipping": 0, "remote": 0, "coupon": 10}
    return bundle({"name": "sqlite-fts5", "version": "1"},
                  sqlite_run(before, "before"), sqlite_run(after, "after"),
                  sqlite_run(before, "restored"), before, after, component,
                  {"producer": "controlled local pipeline"})


class EvidenceProtocolTests(unittest.TestCase):
    def test_same_stage_has_different_evidence_supported_causes(self):
        config = diagnose(sample("config"))["claims"][0]
        model = diagnose(sample("model"))["claims"][0]
        self.assertEqual(config["stage"], model["stage"])
        self.assertEqual(config["cause"], "config_change")
        self.assertEqual(model["cause"], "model_change")
        self.assertIsNone(config["confidence"]["probability"])

    def test_content_tampering_is_rejected(self):
        document = sample()
        document["evidence"][0]["payload"]["component"] = "code"
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            diagnose(document)

    def test_missing_or_unlinked_replay_preserves_stage_without_cause(self):
        document = sample()
        document["evidence"] = []
        claim = diagnose(document)["claims"][0]
        self.assertEqual(claim["stage"], "reranking")
        self.assertIsNone(claim["cause"])
        document = sample()
        payload = document["evidence"][1]["payload"]
        payload["candidate_digest"] = "unrelated"
        document["evidence"][1] = evidence("replay", payload)
        self.assertIsNone(diagnose(document)["claims"][0]["cause"])

    def test_failed_restoration_does_not_support_a_cause(self):
        document = sample()
        payload = document["evidence"][1]["payload"]
        payload["repaired"] = copy.deepcopy(document["candidate"])
        document["evidence"][1] = evidence("replay", payload)
        self.assertIsNone(diagnose(document)["claims"][0]["cause"])

    def test_declared_component_cannot_hide_multiple_changes(self):
        document = sample()
        document["candidate"]["pipeline"]["model"] = {"shipping": 1}
        self.assertFalse(diagnose(document)["comparable"])

    def test_model_can_abstain_without_being_forced_to_copy_rule_cause(self):
        from pydantic_ai.messages import ModelResponse, ToolCallPart
        from pydantic_ai.models.function import FunctionModel
        from evaltrace.investigator import make_agent, Investigation
        def abstain(messages, info):
            return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, {"claims": [{
                "case_id": "r002", "verdict": "regression", "stage": "reranking",
                "cause": None, "evidence_ids": []}]})])
        result = asyncio.run(make_agent(False).run(
            "Investigate", deps=Investigation(sample()), model=FunctionModel(abstain)))
        self.assertIsNone(result.output.claims[0].cause)

    def test_hallucinated_evidence_rejected_in_both_model_strategies(self):
        from pydantic_ai.messages import ModelResponse, ToolCallPart
        from pydantic_ai.models.function import FunctionModel
        from evaltrace.investigator import make_agent, Investigation
        from pydantic_ai.exceptions import UnexpectedModelBehavior
        def wrong(messages, info):
            return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, {"claims": [{
                "case_id": "r002", "verdict": "regression", "stage": "reranking",
                "cause": "config_change", "evidence_ids": ["invented"]}]})])
        for multi in (False, True):
            deps = Investigation(sample())
            with self.assertRaises(UnexpectedModelBehavior):
                asyncio.run(make_agent(multi).run("Investigate", deps=deps, model=FunctionModel(wrong)))
            self.assertTrue(deps.rejected)


if __name__ == "__main__":
    unittest.main()
