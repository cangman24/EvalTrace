"""Keep report evidence faithful and protect input files at the CLI boundary."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from evaltrace.batch import compare_runs
from evaltrace.report import render_markdown


class MarkdownReportTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1]
        self.root = root
        suite = root / "examples/diagnosis15"
        self.baseline = json.loads((suite / "baseline.json").read_text(encoding="utf-8"))
        self.candidate = json.loads((suite / "candidate.json").read_text(encoding="utf-8"))

    def test_report_contains_counts_provenance_and_unresolved_evidence(self):
        report = compare_runs(self.baseline, self.candidate)
        text = render_markdown(report, self.baseline, self.candidate)
        self.assertIn("退化 9 条", text)
        self.assertIn("故障注入", text)
        self.assertIn("r015 · Hit@1 退化，阶段未定", text)
        self.assertIn("有序片段输入存在变化", text)
        self.assertIn("shipping\\_cod", text)
        self.assertIn("证据不足", text)
        self.assertNotIn("## r018", text)

    def test_uncomparable_runs_do_not_show_stage_findings(self):
        changed = copy.deepcopy(self.candidate)
        changed["pipeline"]["reranker"] = "changed"
        report = compare_runs(self.baseline, changed)
        text = render_markdown(report, self.baseline, changed)
        self.assertIn("已暂停", text)
        self.assertIn("pipeline.reranker", text)
        self.assertNotIn("## r015", text)

    def test_cli_refuses_to_overwrite_inputs(self):
        with tempfile.TemporaryDirectory() as temp:
            baseline = Path(temp) / "baseline.json"
            candidate = Path(temp) / "candidate.json"
            baseline.write_text(json.dumps(self.baseline), encoding="utf-8")
            candidate.write_text(json.dumps(self.candidate), encoding="utf-8")
            original = baseline.read_bytes()
            result = subprocess.run(
                [sys.executable, "-m", "evaltrace", "compare-batch",
                 "--baseline", str(baseline), "--candidate", str(candidate),
                 "--markdown", str(baseline)],
                cwd=self.root, capture_output=True, encoding="utf-8",
            )
            self.assertEqual(result.returncode, 2)
            self.assertIn("overwrite", result.stderr)
            self.assertEqual(baseline.read_bytes(), original)

    def test_malformed_trace_is_rendered_as_insufficient_evidence(self):
        broken = copy.deepcopy(self.candidate)
        broken["cases"][0]["pre_rerank"] = 42
        text = render_markdown(compare_runs(self.baseline, broken), self.baseline, broken)
        self.assertIn("r005 · 证据不足", text)
        self.assertIn("缺少或无效记录", text)


if __name__ == "__main__":
    unittest.main()
