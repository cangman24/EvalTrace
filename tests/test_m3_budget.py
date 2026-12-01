"""Verify budget admission before HTTP requests and conservative settlement."""
import asyncio
from pathlib import Path
import sys
import unittest

import httpx
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
from m3_benchmark import Budget, BudgetExceeded


class BudgetTests(unittest.TestCase):
    def test_claim_schema_rejects_ambiguous_synonyms(self):
        from pydantic import ValidationError
        from evaltrace.investigator import Claim
        valid = {"case_id":"example", "verdict":"regression", "stage":"reranking",
                 "cause":"config_change", "evidence_ids":[]}
        for field, wrong in (("verdict","regressed"),("stage","rerank"),("cause","component_change")):
            with self.assertRaises(ValidationError):
                Claim(**{**valid,field:wrong})

    def test_oversized_request_is_rejected_before_reservation(self):
        budget=Budget(0.001)
        request=httpx.Request("POST","https://example.test/chat",json={"max_tokens":512})
        with self.assertRaises(BudgetExceeded):
            asyncio.run(budget.before(request))
        self.assertTrue(budget.stopped)
        self.assertEqual(budget.requests,[])

    def test_known_usage_settles_the_reservation(self):
        budget=Budget(3)
        request=httpx.Request("POST","https://example.test/chat",json={"max_tokens":512})
        asyncio.run(budget.before(request))
        self.assertGreater(budget.reserved_cny,0)
        response=httpx.Response(200,request=request,json={"usage":{"prompt_tokens":100,"completion_tokens":10}})
        asyncio.run(budget.after(response))
        self.assertEqual(budget.reserved_cny,0)
        self.assertAlmostEqual(budget.actual_upper_cny,0.00042)

    def test_failed_response_keeps_full_conservative_reserve(self):
        budget=Budget(3)
        request=httpx.Request("POST","https://example.test/chat",json={"max_tokens":512})
        asyncio.run(budget.before(request))
        reserved=budget.reserved_cny
        asyncio.run(budget.after(httpx.Response(503,request=request,json={"error":"unavailable"})))
        self.assertEqual(budget.actual_upper_cny,reserved)


if __name__=="__main__":
    unittest.main()
