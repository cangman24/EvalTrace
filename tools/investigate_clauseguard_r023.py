"""Verify an r023 gate artifact and replay the same controlled change."""

import argparse
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from verify_clauseguard_r023 import CASE, PROTOCOL, REFERENCE_COMMIT, SETTING, gate_outcome, run_gate
from eval_clauseguard_holdout import score

RUN_NAMES = ("baseline", "candidate", "recovery")
RESPONSE_FIELDS = ("status", "refused", "answer", "citations", "strategy", "facts", "passed")


def read_gate(path, expected_sha256, revision):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("Gate report SHA-256 does not match the evaluate job output")
    report = json.loads(raw)
    if (report["protocol"], report["case"], report["setting"], report["clauseguard_commit"]) != (
        PROTOCOL, CASE, SETTING, revision,
    ):
        raise ValueError("Gate report uses a different case, configuration, or source commit")

    runs = report["runs"]
    if tuple(runs[name]["setting"] for name in RUN_NAMES) != (True, False, True):
        raise ValueError("Expected the controlled rollback of the threshold setting")
    baseline, candidate, recovery = (runs[name]["response"] for name in RUN_NAMES)
    for response in (baseline, candidate, recovery):
        checked = score(SimpleNamespace(status_code=response["status"], json=lambda response=response: response), CASE)
        if checked["passed"] is not response["passed"]:
            raise ValueError("Saved score differs from the current answer contract")
    verdict, _, exit_code = gate_outcome(baseline, candidate, recovery)
    if (verdict, exit_code) != ("regression", 2) or (report["verdict"], report["exit_code"]) != (
        verdict, exit_code,
    ):
        raise ValueError("Gate evidence does not support a confirmed regression")
    return report


def response_differences(original, replay):
    return {
        name: [
            field for field in RESPONSE_FIELDS
            if original["runs"][name]["response"][field] != replay["runs"][name]["response"][field]
        ]
        for name in RUN_NAMES
    }


def investigate(original, digest, source, revision):
    replay = run_gate(source, revision, candidate_enabled=False)
    differences = response_differences(original, replay)
    reproduced = replay["verdict"] == "regression" and not any(differences.values())
    return {
        "case_id": CASE["id"],
        "clauseguard_commit": replay["clauseguard_commit"],
        "gate_report_sha256": digest,
        "verdict": "reproduced_under_tested_change" if reproduced else "not_reproduced_under_tested_change",
        "stage": None,
        "gate_trace_ids": {name: original["runs"][name]["response"]["trace_id"] for name in RUN_NAMES},
        "response_differences": differences,
        "replay": replay,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gate", required=True, type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--revision", default=REFERENCE_COMMIT)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        parser.error("Give each investigation a new report path")
    original = read_gate(args.gate, args.sha256, args.revision)
    report = investigate(original, args.sha256, args.source.resolve(), args.revision)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({
        "case_id": report["case_id"], "verdict": report["verdict"],
        "stage": report["stage"], "report": str(output),
    }, ensure_ascii=False, indent=2))
    raise SystemExit(0 if report["verdict"] == "reproduced_under_tested_change" else 1)


if __name__ == "__main__":
    main()
