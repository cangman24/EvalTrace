"""Reproduce the r015 diagnosis and no-regression control without API access."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    args = parser.parse_args()
    directory = args.directory.resolve()
    if directory.exists():
        parser.error("Use a new directory to preserve previous evidence")
    directory.mkdir(parents=True)
    root = Path(__file__).resolve().parents[1]
    baseline = root / "examples/diagnosis15/baseline.json"
    candidate = root / "examples/diagnosis15/candidate.json"

    def compare(name, target):
        with (directory / f"{name}.json").open("w", encoding="utf-8") as output:
            subprocess.run(
                [sys.executable, "-m", "evaltrace", "compare-batch",
                 "--baseline", str(baseline), "--candidate", str(target),
                 "--markdown", str(directory / f"{name}.md")],
                cwd=root, stdout=output, check=True, timeout=30,
            )
        return json.loads((directory / f"{name}.json").read_text(encoding="utf-8"))

    report = compare("diagnosis", candidate)
    control = compare("control", baseline)
    expected = dict(regression=9, improvement=0, unchanged=3, insufficient_evidence=3)
    if not report["comparable"] or report["counts"] != expected:
        raise AssertionError("Development fixture counts changed; inspect diagnosis.json")
    stages = Counter(item["stage"] or "unresolved" for item in report["findings"]
                     if item["verdict"] == "regression")
    if stages != Counter(retrieval=3, reranking=3, unresolved=3):
        raise AssertionError("Unexpected stage attribution")
    focus = next(item for item in report["findings"] if item["case_id"] == "r015")
    if focus["verdict"] != "regression" or focus["stage"] is not None:
        raise AssertionError("r015 must retain an unresolved stage")
    if not control["comparable"] or control["counts"] != dict(
        regression=0, improvement=0, unchanged=15, insufficient_evidence=0
    ) or control["findings"]:
        raise AssertionError("Identical inputs must not establish a regression")
    summary = {
        "scenario": "development_fault_injection",
        "counts": report["counts"],
        "regression_stages": dict(stages),
        "focus_case": {key: focus[key] for key in (
            "case_id", "verdict", "stage", "reason",
            "baseline_hit_at_1", "candidate_hit_at_1"
        )},
        "control_unchanged": 15,
        "api_requests": 0,
    }
    (directory / "verification.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
