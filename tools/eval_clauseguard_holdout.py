"""Run frozen business cases against a clean ClauseGuard snapshot."""
import argparse
from collections import defaultdict
from contextlib import contextmanager
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "examples/clauseguard-holdout-v1/cases.json"


def normalize(query):
    return "".join(character for character in query.casefold() if character.isalnum())


def validate_cases(snapshot, cases):
    original = snapshot / "eval/dataset/rag_eval.jsonl"
    seen = {normalize(json.loads(line)["query"])
            for line in original.read_text(encoding="utf-8").splitlines() if line.strip()}
    identities = {row["id"] for row in cases}
    if len(identities) != len(cases):
        raise ValueError("Duplicate holdout ID")
    for row in cases:
        normalized = normalize(row["query"])
        if normalized in seen:
            raise ValueError(f"Duplicate or previously used query: {row['id']}")
        seen.add(normalized)


@contextmanager
def snapshot_of(repository, commit):
    archive = subprocess.check_output(
        ["git", "-C", str(repository), "archive", "--format=zip", commit]
    )
    previous = Path.cwd()
    with tempfile.TemporaryDirectory(prefix="clauseguard-holdout-") as directory:
        snapshot = Path(directory) / "snapshot"
        run_directory = Path(directory) / "runtime"
        run_directory.mkdir()
        with zipfile.ZipFile(io.BytesIO(archive)) as source:
            source.extractall(snapshot)
        sys.path.insert(0, str(snapshot))
        os.chdir(run_directory)
        try:
            yield snapshot
        finally:
            os.chdir(previous)
            sys.path.pop(0)


def score(response, case):
    body = response.json()
    answer = body.get("answer", "")
    citations = body.get("citations", [])
    cited_sections = {(citation["title"], citation["section"]) for citation in citations}
    facts = []
    for target in case["facts"]:
        facts.append({
            "label": target["label"],
            "in_answer": bool(re.search(target["answer_regex"], answer, re.IGNORECASE)),
            "cited": any((entry["title"], entry["section"]) in cited_sections
                         for entry in target["citations"]),
        })
    return {
        "status": response.status_code,
        "refused": body.get("refused"),
        "answer": answer,
        "citations": citations,
        "strategy": body.get("strategy"),
        "token_usage": body.get("token_usage"),
        "facts": facts,
        "passed": response.status_code == 200 and body.get("refused") is False
        and all(fact["in_answer"] and fact["cited"] for fact in facts),
    }


def evaluate(snapshot, cases, enabled, *, include_trace=False):
    from app.config.settings import Settings
    from app.main import create_app
    from fastapi.testclient import TestClient

    settings = Settings(
        _env_file=None, app_env="testing", log_level="WARNING", api_v1_prefix="/api/v1",
        knowledge_dir=str(snapshot / "knowledge"), database_url="sqlite+aiosqlite:///:memory:",
        deepseek_api_key="", embedding_api_key="", embedding_base_url="",
        redis_url="", qdrant_url="", mcp_remote_url="", mcp_enabled=False,
        local_embedding_enabled=False, local_embedding_force=False,
        cross_encoder_enabled=False, cross_encoder_force=False,
        unstructured_enabled=False, unstructured_force=False, threshold_route_enabled=enabled,
    )
    results = {}
    with patch("app.main.get_settings", return_value=settings), TestClient(create_app(settings)) as client:
        for row in cases:
            response = client.post("/api/v1/chat", json={
                "message": row["query"], "user_id": "business-holdout",
            })
            results[row["id"]] = score(response, row)
            if include_trace:
                results[row["id"]]["trace_id"] = response.headers.get("x-trace-id")
    return results


def build_report(manifest, checksum, baseline, enabled):
    rows = []
    groups = defaultdict(lambda: {"total": 0, "baseline": 0, "enabled": 0,
                                  "baseline_facts": 0, "enabled_facts": 0, "facts": 0})
    differences = {"gains": [], "losses": [], "response_changes": []}
    for case in manifest["cases"]:
        case_id = case["id"]
        before, after = baseline[case_id], enabled[case_id]
        rows.append({"id": case_id, "group": case["group"], "query": case["query"],
                     "baseline": before, "enabled": after})
        group = groups[case["group"]]
        group["total"] += 1
        group["baseline"] += before["passed"]
        group["enabled"] += after["passed"]
        group["facts"] += len(case["facts"])
        for mode, score_row in (("baseline", before), ("enabled", after)):
            group[mode + "_facts"] += sum(fact["in_answer"] and fact["cited"]
                                          for fact in score_row["facts"])
        if before["passed"] != after["passed"]:
            differences["gains" if after["passed"] else "losses"].append(case_id)
        if any(before[key] != after[key] for key in ("status", "refused", "answer", "citations")):
            differences["response_changes"].append(case_id)
    return {
        "protocol": manifest["protocol"], "suite_sha256": checksum,
        "clauseguard_commit": manifest["clauseguard_commit"],
        "runtime": manifest["runtime"], "scoring": manifest["score"],
        "generation": "offline_extractive", "model_api_requests": 0,
        "overall": {key: sum(group[key] for group in groups.values())
                    for key in ("total", "baseline", "enabled", "facts", "baseline_facts", "enabled_facts")},
        "by_group": dict(groups), **differences, "cases": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True,
                        help="Local ClauseGuard repository with the frozen implementation commit")
    parser.add_argument("--output", type=Path, required=True, help="New JSON report path")
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        parser.error("Give each run a new report path")
    suite_bytes = SUITE.read_bytes()
    manifest = json.loads(suite_bytes)
    with snapshot_of(args.source.resolve(), manifest["clauseguard_commit"]) as snapshot:
        validate_cases(snapshot, manifest["cases"])
        baseline = evaluate(snapshot, manifest["cases"], False)
        enabled = evaluate(snapshot, manifest["cases"], True)
    report = build_report(manifest, hashlib.sha256(suite_bytes).hexdigest(), baseline, enabled)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({key: value for key, value in report.items() if key != "cases"},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
