"""Check ClauseGuard r023's answer and citation against a known-good configuration."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess

from eval_clauseguard_holdout import evaluate, snapshot_of
from evaltrace.business import R023_CASE as CASE, R023_PROTOCOL as PROTOCOL, gate_outcome, scoring_identity

REFERENCE_COMMIT = "2a82d1405745bd905a368d155f2918a26d8c7616"
SETTING = "THRESHOLD_ROUTE_ENABLED"


def run_gate(source, revision, candidate_enabled):
    commit = subprocess.check_output(
        ["git", "-C", str(source), "rev-parse", "--verify", "--end-of-options", revision + "^{commit}"],
        text=True,
    ).strip()
    with snapshot_of(source, commit) as snapshot:
        verification = {
            "scoring": scoring_identity(),
            "inputs": {
                "policy_sha256": hashlib.sha256((snapshot / "knowledge/coupons.md").read_bytes()).hexdigest(),
                "dependency_lock_sha256": hashlib.sha256((snapshot / "uv.lock").read_bytes()).hexdigest(),
            },
        }
        runs = {}
        for name, enabled in (("baseline", True), ("candidate", candidate_enabled), ("recovery", True)):
            runs[name] = {
                "setting": enabled,
                "scenario": "controlled_fault" if name == "candidate" and not enabled else "known_good",
                "response": evaluate(snapshot, [CASE], enabled, include_trace=True)[CASE["id"]],
            }

    verdict, reason, exit_code = gate_outcome(
        runs["baseline"]["response"], runs["candidate"]["response"], runs["recovery"]["response"],
    )
    return {
        "protocol": PROTOCOL,
        "case": CASE,
        "clauseguard_commit": commit,
        "endpoint": "POST /api/v1/chat",
        "generation": "offline_extractive",
        "model_api_requests": 0,
        "origin": "observed_offline_api",
        "verification": verification,
        "setting": SETTING,
        "verdict": verdict,
        "stage": None,
        "reason": reason,
        "exit_code": exit_code,
        "runs": runs,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="Local ClauseGuard repository")
    parser.add_argument("--revision", default=REFERENCE_COMMIT, help="ClauseGuard commit to test")
    parser.add_argument("--candidate", choices=("enabled", "disabled"), required=True)
    parser.add_argument("--output", type=Path, required=True, help="New JSON report path")
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        parser.error("Give each run a new report path")

    report = run_gate(args.source.resolve(), args.revision, args.candidate == "enabled")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({
        "case_id": CASE["id"], "verdict": report["verdict"], "stage": report["stage"],
        "exit_code": report["exit_code"],
        "checks": {name: run["response"]["passed"] for name, run in report["runs"].items()},
        "report": str(output),
    }, ensure_ascii=False, indent=2))
    raise SystemExit(report["exit_code"])


if __name__ == "__main__":
    main()
