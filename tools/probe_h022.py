"""Compare frozen h022 paraphrases and neighboring policies without tuning."""

import argparse
from collections import Counter
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import platform
import re
import subprocess
import sys
import time
from unittest.mock import patch

from eval_clauseguard_holdout import ROOT, normalize, snapshot_of
from investigate_h022 import observe
from evaltrace.business import normalize_excerpt

SUITE = ROOT / "examples/h022-probe-v1/cases.json"
FREEZE_COMMIT = "a470ad8e7a7743c99b3c018d41dd83ade10fa757"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def frozen_suite():
    raw = SUITE.read_bytes()
    frozen = subprocess.check_output(
        [
            "git",
            "-C",
            str(ROOT),
            "show",
            f"{FREEZE_COMMIT}:examples/h022-probe-v1/cases.json",
        ]
    )
    if raw != frozen:
        raise ValueError("The probe suite differs from its pre-execution commit")
    suite = json.loads(raw)
    rows = suite["cases"]
    if len(rows) != 16 or len({row["id"] for row in rows}) != 16:
        raise ValueError("Expected all 16 unique frozen cases")
    if Counter(row["group"] for row in rows) != suite["analysis_plan"]["groups"]:
        raise ValueError("Unexpected group denominators")
    return suite


def validate_policy(snapshot, suite):
    files = sorted((snapshot / "data/policies/travel").glob("*.md"))
    clauses = {}
    for path in files:
        for match in re.finditer(
            r"^## ([A-Z]+-\d+)\b[^\n]*\n(.*?)(?=^## |\Z)",
            path.read_text(encoding="utf-8"),
            re.M | re.S,
        ):
            clauses[match[1]] = match[2]
    for row in suite["cases"]:
        clause = clauses[row["required_clause"]]
        if normalize_excerpt(row["required_statement"]) not in normalize_excerpt(
            clause
        ):
            raise ValueError(
                f"Required excerpt is absent from its labeled clause: {row['id']}"
            )
        if suite["policy_version"] not in clause:
            raise ValueError("Policy version changed")
    return {
        "policy_files": {path.name: digest(path) for path in files},
        "dependency_lock_sha256": digest(snapshot / "uv.lock"),
    }


def check_novelty(snapshot, suite, directories):
    texts = []
    for directory in directories:
        for path in (snapshot / directory).rglob("*"):
            if path.is_file() and path.suffix in {".py", ".md", ".json", ".jsonl"}:
                texts.append(normalize(path.read_text(encoding="utf-8")))
    collisions = [
        row["id"]
        for row in suite["cases"]
        if any(normalize(row["query"]) in text for text in texts)
    ]
    if collisions:
        raise ValueError(f"Previously present normalized questions: {collisions}")
    return {"files_scanned": len(texts), "normalized_question_collisions": collisions}


def run_version(source, revision, suite):
    started = time.perf_counter()
    commit = subprocess.check_output(
        [
            "git",
            "-C",
            str(source),
            "rev-parse",
            "--verify",
            "--end-of-options",
            revision + "^{commit}",
        ],
        text=True,
    ).strip()
    rows = []
    posts = 0
    with snapshot_of(source, commit) as snapshot:
        inputs = validate_policy(snapshot, suite)
        novelty = check_novelty(snapshot, suite, ("app", "data", "eval", "tests"))
        from app.retrieval.hybrid import normalize_travel_query
        from fastapi.testclient import TestClient

        original_post = TestClient.post

        def counted_post(self, url, *args, **kwargs):
            nonlocal posts
            if url == "/api/v1/chat":
                posts += 1
            return original_post(self, url, *args, **kwargs)

        with patch.object(TestClient, "post", counted_post):
            for case in suite["cases"]:
                protocol = {
                    **case,
                    "case_id": case["id"],
                    "policy_version": suite["policy_version"],
                }
                row = {
                    "id": case["id"],
                    "group": case["group"],
                    "query": case["query"],
                    "normalized_query": normalize_travel_query(case["query"]),
                }
                try:
                    row["observation"] = observe(snapshot, protocol, "")
                    row["passed"] = row["observation"]["response"]["passed"]
                except Exception as exc:
                    row.update(
                        passed=False,
                        error={"type": type(exc).__name__, "message": str(exc)},
                    )
                rows.append(row)
    return {
        "source_commit": commit,
        "inputs": inputs,
        "novelty": novelty,
        "suite_sha256": digest(SUITE),
        "rows": rows,
        "environment": {
            "python": platform.python_version(),
            "system": platform.system(),
            "packages": {
                name: version(name)
                for name in (
                    "fastapi",
                    "httpx",
                    "pydantic",
                    "langgraph",
                    "jieba",
                    "rank-bm25",
                )
            },
        },
        "elapsed_seconds": round(time.perf_counter() - started, 3),
        "execution": {
            "case_attempts": len(rows),
            "api_post_attempts": posts,
            "completed_api_responses": sum("observation" in row for row in rows),
            "execution_errors": sum("error" in row for row in rows),
            "retries": 0,
        },
    }


def summarize(suite, baseline, candidate):
    for key in ("inputs", "suite_sha256", "environment"):
        if baseline[key] != candidate[key]:
            raise ValueError(f"Incomparable runs: {key}")
    expected_ids = [row["id"] for row in suite["cases"]]
    if any(
        [row["id"] for row in report["rows"]] != expected_ids
        for report in (baseline, candidate)
    ):
        raise ValueError("Each version must retain all cases in frozen order")
    groups = {}
    gains, regressions, remaining_failures, changed_neighbors = [], [], [], []
    for case, before, after in zip(suite["cases"], baseline["rows"], candidate["rows"]):
        group = groups.setdefault(
            case["group"], {"total": 0, "baseline_passed": 0, "candidate_passed": 0}
        )
        group["total"] += 1
        group["baseline_passed"] += before["passed"]
        group["candidate_passed"] += after["passed"]
        if not before["passed"] and after["passed"]:
            gains.append(case["id"])
        if before["passed"] and not after["passed"]:
            regressions.append(case["id"])
        if not after["passed"]:
            remaining_failures.append(case["id"])
        if (
            case["group"].startswith("neighbor")
            and before["normalized_query"] != after["normalized_query"]
        ):
            changed_neighbors.append(case["id"])
    observations = [
        row["observation"]["response"]
        for report in (baseline, candidate)
        for row in report["rows"]
        if "observation" in row
    ]
    traces = [response["trace_id"] for response in observations]
    if len(set(traces)) != len(traces) or any(not trace for trace in traces):
        raise ValueError("Completed calls require distinct trace IDs")
    if any(
        response["body"].get("token_usage", {}).get("total_tokens") != 0
        for response in observations
    ):
        raise ValueError("Offline token evidence missing or nonzero")
    errors = sum(
        report["execution"]["execution_errors"] for report in (baseline, candidate)
    )
    return {
        "protocol": suite["protocol"],
        "freeze_commit": FREEZE_COMMIT,
        "suite_sha256": baseline["suite_sha256"],
        "groups": groups,
        "gains": gains,
        "regressions": regressions,
        "remaining_failures": remaining_failures,
        "neighbor_search_text_changed": changed_neighbors,
        "status": "incomplete" if errors else "completed",
        "decision": "incomplete"
        if errors
        else "stop_and_review"
        if regressions
        else "report_bounded_results",
        "verification": {
            "case_attempts": sum(
                r["execution"]["case_attempts"] for r in (baseline, candidate)
            ),
            "api_post_attempts": sum(
                r["execution"]["api_post_attempts"] for r in (baseline, candidate)
            ),
            "completed_api_responses": len(observations),
            "independent_trace_ids": len(set(traces)),
            "execution_errors": errors,
            "retries": 0,
            "model_api_requests": 0,
            "human_efficiency_measured": False,
        },
        "limitations": [
            suite["authorship"],
            suite["contract"],
            "Identical offline settings; no general model or human efficiency claims.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--directory", type=Path)
    parser.add_argument("--worker-revision")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    suite = frozen_suite()
    if args.worker_revision:
        if not args.output or args.output.exists():
            parser.error("Worker requires a new output path")
        result = run_version(args.source.resolve(), args.worker_revision, suite)
        args.output.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        return
    if not args.directory or args.directory.exists():
        parser.error("Use a new output directory")
    directory = args.directory.resolve()
    directory.mkdir(parents=True)
    with snapshot_of(ROOT, suite["reference_evaltrace_revision"]) as snapshot:
        reference_novelty = check_novelty(
            snapshot, suite, ("tools", "tests", "examples", "docs")
        )
    reports = {}
    for label in ("baseline", "candidate"):
        path = directory / f"{label}.json"
        subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                "-B",
                str(Path(__file__).resolve()),
                "--source",
                str(args.source.resolve()),
                "--worker-revision",
                suite[label + "_revision"],
                "--output",
                str(path),
            ],
            check=True,
            timeout=120,
        )
        reports[label] = json.loads(path.read_text(encoding="utf-8"))
    summary = summarize(suite, reports["baseline"], reports["candidate"])
    summary["novelty_reference"] = reference_novelty
    summary["artifacts"] = {
        label: {
            "file": label + ".json",
            "sha256": digest(directory / (label + ".json")),
            "source_commit": reports[label]["source_commit"],
        }
        for label in reports
    }
    summary["runner_sha256"] = hashlib.sha256(
        Path(__file__).read_text(encoding="utf-8").encode()
    ).hexdigest()
    summary["observer_sha256"] = hashlib.sha256(
        (ROOT / "tools/investigate_h022.py").read_text(encoding="utf-8").encode()
    ).hexdigest()
    (directory / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
