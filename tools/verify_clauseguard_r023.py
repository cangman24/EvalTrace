"""Check ClauseGuard r023's answer and citation against a known-good configuration."""

import argparse
import json
from pathlib import Path
import subprocess

from eval_clauseguard_holdout import evaluate, snapshot_of

REFERENCE_COMMIT = "2a82d1405745bd905a368d155f2918a26d8c7616"
PROTOCOL = "clauseguard-r023-service-gate-v1"
SETTING = "THRESHOLD_ROUTE_ENABLED"
CASE = {
    "id": "r023",
    "query": "NEW10满多少能用",
    "facts": [{
        "label": "NEW10 满 99 元减 10 元",
        "answer_regex": r"满\s*99\s*(?:元)?\s*减\s*10(?!\d|\.\d)",
        "citations": [{"title": "coupons", "section": "新客券 NEW10"}],
    }],
}


def gate_outcome(baseline, candidate, recovery):
    responses = (baseline, candidate, recovery)
    if any(row["status"] != 200 or not isinstance(row["refused"], bool) for row in responses):
        return "incomplete", "The chat endpoint did not return a valid answer response for every run.", 1
    if not baseline["passed"] or not recovery["passed"]:
        return "incomplete", "The known-good configuration failed its baseline or recovery check.", 1
    if any(baseline[field] != recovery[field] for field in ("answer", "citations", "strategy")):
        return "incomplete", "The recovery response did not match the baseline.", 1
    if candidate["passed"]:
        return "pass", "The candidate met the answer and citation requirements.", 0
    return "regression", "The candidate failed the business check and restoring the setting recovered it.", 2


def run_gate(source, revision, candidate_enabled):
    commit = subprocess.check_output(
        ["git", "-C", str(source), "rev-parse", "--verify", "--end-of-options", revision + "^{commit}"],
        text=True,
    ).strip()
    with snapshot_of(source, commit) as snapshot:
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
