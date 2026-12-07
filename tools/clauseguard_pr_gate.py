"""Compare ClauseGuard revisions against a frozen offline business contract."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from eval_clauseguard_holdout import evaluate, score
from verify_clauseguard_r023 import CASE


# BEGIN PORTABLE RUNNER
REVISIONS = ("baseline", "candidate")
RESPONSE_FIELDS = ("status", "refused", "answer", "citations", "strategy", "facts", "passed")


def git(source, *args):
    return subprocess.check_output(["git", "-C", str(source), *args], text=True).strip()


def probe(source, output):
    sys.path.insert(0, str(source))
    result = evaluate(source, [CASE], CASE.get("threshold_route_enabled", True), include_trace=True)[CASE["id"]]
    output.write_text(json.dumps(result, ensure_ascii=False) + "\n", encoding="utf-8")


def compare(baseline, candidate):
    roots = {"baseline": baseline, "candidate": candidate}
    revisions = {name: git(path, "rev-parse", "HEAD") for name, path in roots.items()}
    report = {"case": CASE, "revisions": revisions,
              "threshold_route_enabled": CASE.get("threshold_route_enabled", True),
              "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "model_api_requests": 0, "stage": None, "verdict": "incomplete", "exit_code": 1}
    inputs = {
        name: git(path, "rev-parse", "HEAD:" + CASE.get("policy_path", "knowledge"), "HEAD:uv.lock").splitlines()
        for name, path in roots.items()
    }
    report["input_blobs"] = {
        name: dict(zip(("knowledge_tree", "dependency_lock"), identities))
        for name, identities in inputs.items()
    }
    if inputs["baseline"] != inputs["candidate"]:
        report["reason"] = "Knowledge or dependency lock changed between snapshots."
        return report
    for path in roots.values():
        if git(path, "status", "--porcelain", "--untracked-files=normal"):
            raise ValueError(f"Files differ from the selected commit: {path}")

    responses = {}
    with tempfile.TemporaryDirectory(prefix="evaltrace-pr-") as temporary:
        directory = Path(temporary)
        for name, path in roots.items():
            runtime = directory / name
            runtime.mkdir()
            result = runtime / "response.json"
            subprocess.run(
                [sys.executable, str(Path(__file__).resolve()), "probe",
                 "--source", str(path), "--output", str(result)],
                cwd=runtime, check=True,
            )
            responses[name] = json.loads(result.read_text(encoding="utf-8"))
    report["responses"] = responses
    if any(item["status"] != 200 or not item["trace_id"] or not isinstance(item["refused"], bool)
           for item in responses.values()):
        report["reason"] = "An endpoint response was incomplete."
    elif not responses["baseline"]["passed"]:
        report["reason"] = "The baseline failed the answer or citation contract."
    elif not responses["candidate"]["passed"]:
        report.update(verdict="regression", exit_code=2,
                      reason="The baseline passed and the candidate failed the answer contract.")
    else:
        report.update(verdict="pass", exit_code=0,
                      reason="Both revisions satisfy the answer and citation contract.")
    return report


def read_regression(gate, digest, pull_request, revisions):
    raw = gate.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("Gate report SHA-256 does not match the gate job output")
    report = json.loads(raw)
    if (report["pull_request"], report["revisions"], report["case"]) != (pull_request, revisions, CASE):
        raise ValueError("Gate report refers to a different pull request, commit, or case")
    runner_digest = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    if ("runner_sha256" in report or CASE.get("policy_path")) and report.get("runner_sha256") != runner_digest:
        raise ValueError("Gate report belongs to a different runner")

    responses = report["responses"]
    from types import SimpleNamespace
    for response in responses.values():
        checked = score(SimpleNamespace(status_code=response["status"], json=lambda response=response: response), CASE)
        if checked["passed"] is not response["passed"]:
            raise ValueError("Gate evidence does not show a confirmed business regression under the current contract")
    if (report["verdict"], report["exit_code"], report["threshold_route_enabled"]) != (
        "regression", 2, CASE.get("threshold_route_enabled", True),
    ) or [responses[name]["passed"] for name in REVISIONS] != [True, False] or any(
        row["status"] != 200 or not row["trace_id"] or not isinstance(row["refused"], bool)
        for row in (responses[name] for name in REVISIONS)
    ):
        raise ValueError("Gate evidence does not show a confirmed business regression")
    return report


def investigate(gate, digest, pull_request, baseline, candidate):
    revisions = {
        "baseline": git(baseline, "rev-parse", "HEAD"),
        "candidate": git(candidate, "rev-parse", "HEAD"),
    }
    original = read_regression(gate, digest, pull_request, revisions)
    replay = compare(baseline, candidate)
    differences = {
        name: [
            field for field in RESPONSE_FIELDS
            if original["responses"][name].get(field) != replay.get("responses", {}).get(name, {}).get(field)
        ]
        for name in REVISIONS
    }
    reproduced = (replay["verdict"] == "regression"
                  and replay["revisions"] == revisions
                  and replay["input_blobs"] == original["input_blobs"]
                  and all(not fields for fields in differences.values()))
    reason = replay["reason"]
    if reproduced:
        reason = "Both API responses matched the gate evidence."
    elif replay["verdict"] == "regression":
        reason = "Replay found a regression but its evidence differed from the gate report."
    return {
        "case": CASE,
        "pull_request": pull_request,
        "revisions": revisions,
        "gate_report_sha256": digest,
        "gate_trace_ids": {name: original["responses"][name]["trace_id"] for name in REVISIONS},
        "response_differences": differences,
        "verdict": "reproduced_under_tested_change" if reproduced else "not_reproduced_under_tested_change",
        "reason": reason,
        "stage": None,
        "exit_code": 0 if reproduced else 1,
        "replay": replay,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    child = commands.add_parser("probe")
    child.add_argument("--source", required=True, type=Path)
    child.add_argument("--output", required=True, type=Path)
    gate = commands.add_parser("compare")
    investigation = commands.add_parser("investigate")
    for command in (gate, investigation):
        command.add_argument("--baseline", required=True, type=Path)
        command.add_argument("--candidate", required=True, type=Path)
        command.add_argument("--output", required=True, type=Path)
        required = command is investigation
        command.add_argument("--repository", required=required)
        command.add_argument("--pr-number", required=required, type=int)
    investigation.add_argument("--gate", required=True, type=Path)
    investigation.add_argument("--sha256", required=True)
    args = parser.parse_args()
    if args.command == "probe":
        probe(args.source.resolve(), args.output.resolve())
        return
    output = args.output.resolve()
    if output.exists():
        parser.error("Give each comparison a new report path")
    if bool(args.repository) != (args.pr_number is not None):
        parser.error("Supply --repository and --pr-number together")
    baseline, candidate = args.baseline.resolve(), args.candidate.resolve()
    pull_request = {"repository": args.repository, "number": args.pr_number}
    try:
        if args.command == "investigate":
            report = investigate(args.gate, args.sha256, pull_request, baseline, candidate)
        else:
            report = compare(baseline, candidate)
            if args.repository:
                report["pull_request"] = pull_request
    except (ValueError, OSError, subprocess.SubprocessError, KeyError, TypeError) as error:
        report = {"case": CASE, "pull_request": pull_request, "verdict": "incomplete",
                  "reason": type(error).__name__ + ": " + str(error), "exit_code": 1, "stage": None}
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(f"{CASE['id']}: {report['verdict']}. {report['reason']}")
    print(f"Report: {output}")
    raise SystemExit(report["exit_code"])


if __name__ == "__main__":
    main()
