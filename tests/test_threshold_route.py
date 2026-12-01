import sys
from pathlib import Path
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from export_adaptive_rag import threshold_section


class ThresholdRouteTests(unittest.TestCase):
    def test_requires_a_unique_exact_identifier_in_a_threshold_query(self):
        exact = SimpleNamespace(section="新客券 NEW10")
        longer = SimpleNamespace(section="活动券 NEW100")
        self.assertIs(threshold_section("new10满多少能用", [exact, longer]), exact)
        self.assertIsNone(threshold_section("NEW10满多少能用", [longer]))
        self.assertIsNone(threshold_section("NEW10满多少能用", [exact, exact]))

    def test_eligibility_and_multi_identifier_queries_keep_the_existing_path(self):
        exact = SimpleNamespace(section="新客券 NEW10")
        self.assertIsNone(threshold_section("秒杀能用NEW10吗能不能叠加PLUS运费券", [exact]))
        self.assertIsNone(threshold_section("NEW10和SHIP0使用门槛", [exact]))
