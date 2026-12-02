"""Compare a ClauseGuard PR against the baseline with the same r023 contract."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from eval_clauseguard_holdout import evaluate
from verify_clauseguard_r023 import CASE


# BEGIN PORTABLE RUNNER
def git(source, *args):
    return subprocess.check_output(["git", "-C", str(source), *args], text=True).strip()


def probe(source, output):
    sys.path.insert(0, str(source))
    result = evaluate(source, [CASE], True, include_trace=True)[CASE["id"]]
    output.write_text(json.dumps(result, ensure_ascii=False) + "\n", encoding="utf-8")


def compare(baseline, candidate):
    roots = {"baseline": baseline, "candidate": candidate}
    revisions = {name: git(path, "rev-parse", "HEAD") for name, path in roots.items()}
    report = {"case": CASE, "revisions": revisions, "threshold_route_enabled": True,
              "model_api_requests": 0, "stage": None, "verdict": "incomplete", "exit_code": 1}
    inputs = {
        name: git(path, "rev-parse", "HEAD:knowledge", "HEAD:uv.lock").splitlines()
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
        if subprocess.run(["git", "-C", str(path), "diff", "--quiet", "HEAD", "--"]).returncode:
            raise ValueError(f"Tracked files differ from the selected commit: {path}")

    responses = {}
    with tempfile.TemporaryDirectory(prefix="evaltrace-r023-pr-") as temporary:
        directory = Path(temporary)
        for name, path in roots.items():
            result = directory / f"{name}.json"
            subprocess.run(
                [sys.executable, str(Path(__file__).resolve()), "probe",
                 "--source", str(path), "--output", str(result)],
                cwd=directory, check=True,
            )
            responses[name] = json.loads(result.read_text(encoding="utf-8"))
    report["responses"] = responses
    if any(item["status"] != 200 or not item["trace_id"] or not isinstance(item["refused"], bool)
           for item in responses.values()):
        report["reason"] = "An endpoint response was incomplete."
    elif not responses["baseline"]["passed"]:
        report["reason"] = "The baseline failed the r023 answer or citation contract."
    elif not responses["candidate"]["passed"]:
        report.update(verdict="regression", exit_code=2,
                      reason="The baseline passed and the candidate failed the r023 contract.")
    else:
        report.update(verdict="pass", exit_code=0,
                      reason="Both revisions satisfy the answer and citation contract.")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    child = commands.add_parser("probe")
    child.add_argument("--source", required=True, type=Path)
    child.add_argument("--output", required=True, type=Path)
    gate = commands.add_parser("compare")
    gate.add_argument("--baseline", required=True, type=Path)
    gate.add_argument("--candidate", required=True, type=Path)
    gate.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.command == "probe":
        probe(args.source.resolve(), args.output.resolve())
        return
    output = args.output.resolve()
    if output.exists():
        parser.error("Give each comparison a new report path")
    report = compare(args.baseline.resolve(), args.candidate.resolve())
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(f"r023: {report['verdict']}. {report['reason']}")
    print(f"Report: {output}")
    raise SystemExit(report["exit_code"])


if __name__ == "__main__":
    main()
