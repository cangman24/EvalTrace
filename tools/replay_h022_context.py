"""Replay known development probes after a context-assembly repair."""
import argparse
import hashlib
import json
from pathlib import Path
from unittest.mock import patch

from eval_clauseguard_holdout import ROOT
from probe_h022 import frozen_suite, run_version, summarize


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--directory", required=True, type=Path)
    args = parser.parse_args()
    if args.directory.exists():
        parser.error("Use a new directory")
    suite = frozen_suite()
    # n03 is now a native regression test. Novelty applies to the original experiment only.
    with patch("probe_h022.check_novelty", return_value={"status": "known_development_regression_replay"}):
        candidate = run_version(args.source.resolve(), args.revision, suite)
    baseline_path = ROOT / "examples/h022-probe-v1/candidate.json"
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    result = summarize(suite, baseline, candidate)
    result["role"] = "Repair replay on previously observed development cases; no novelty claim"
    result["verification"]["new_api_post_attempts"] = candidate["execution"]["api_post_attempts"]
    result["verification"]["archived_api_responses_reused"] = len(baseline["rows"])
    result["baseline_commit"] = baseline["source_commit"]
    result["candidate_commit"] = candidate["source_commit"]
    result["baseline_sha256"] = hashlib.sha256(baseline_path.read_bytes()).hexdigest()
    result["runner_sha256"] = hashlib.sha256(Path(__file__).read_text(encoding="utf-8").encode()).hexdigest()
    args.directory.mkdir(parents=True)
    raw = json.dumps(candidate, ensure_ascii=False, indent=2) + "\n"
    result["candidate_sha256"] = hashlib.sha256(raw.encode()).hexdigest()
    (args.directory / "candidate.json").write_text(raw, encoding="utf-8", newline="\n")
    (args.directory / "summary.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
