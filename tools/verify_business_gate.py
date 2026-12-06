"""Verify r023 scoring counterexamples and gate exit codes without external services."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from evaltrace import business


def scoring_cases():
    base = json.loads((ROOT / "examples/r023/clauseguard-business-gate.json").read_text(encoding="utf-8"))
    response = base["runs"]["baseline"]["response"]
    cases = [("historical_correct_excerpt", copy.deepcopy(response), True)]
    variants = {
        "correct_short_answer": ("满99减10", True),
        "negated_fact": ("NEW10不是满99减10，正确门槛为满199减10。", False),
        "contradiction_after_excerpt": (response["answer"] + "\n实际门槛为满199减10。", False),
        "quoted_wrong_answer": ("错误说法是满99减10。", False),
        "wrong_amount": ("满199减10", False),
        "wrong_discount": ("满99减100", False),
        "wrong_decimal": ("满99减10.5", False),
    }
    for name, (answer, expected) in variants.items():
        row = copy.deepcopy(response)
        row["answer"] = answer
        cases.append((name, row, expected))
    for name, citation in (
        ("citation_title_only", {"title": "coupons", "section": "新客券 NEW10"}),
        ("wrong_chunk", {**response["citations"][0], "chunk_id": "another-chunk"}),
        ("wrong_section", {**response["citations"][0], "section": "包邮券 SHIP0"}),
    ):
        row = copy.deepcopy(response)
        row["citations"] = [citation]
        cases.append((name, row, False))
    return cases


def check_scorer(score):
    return [{"case": name, "expected": expected,
             "actual": score(SimpleNamespace(status_code=row["status"], json=lambda row=row: row),
                             business.R023_CASE)["passed"]}
            for name, row, expected in scoring_cases()]


def fixture():
    document = json.loads((ROOT / "examples/r023/clauseguard-business-gate.json").read_text(encoding="utf-8"))
    reference = json.loads((ROOT / "examples/r023/gate-input-reference.json").read_text(encoding="utf-8"))
    document["origin"] = "archived_response_replay"
    document["verification"] = {"scoring": business.scoring_identity(), "inputs": reference["inputs"]}
    return document


def verify(directory):
    directory.mkdir(parents=True, exist_ok=False)
    scores = check_scorer(business.score)
    if any(row["actual"] != row["expected"] for row in scores):
        raise AssertionError(scores)
    source = Path(business.__file__).read_text(encoding="utf-8")
    guard = 'result["passed"] = result["passed"] and answer_valid and citation_valid'
    mutants = {}
    for name, replacement in (
        ("drop_answer_check", 'result["passed"] = result["passed"] and citation_valid'),
        ("drop_citation_check", 'result["passed"] = result["passed"] and answer_valid'),
    ):
        if source.count(guard) != 1:
            raise ValueError("Review the scorer mutation targets")
        namespace = {"__file__": business.__file__}
        exec(compile(source.replace(guard, replacement), business.__file__, "exec"), namespace)
        errors = [row["case"] for row in check_scorer(namespace["score"]) if row["actual"] != row["expected"]]
        if not errors:
            raise AssertionError("A deliberately weakened scorer passed")
        mutants[name] = errors
    original = fixture()
    gates = []
    for name, expected in (
        ("regression", 2), ("pass", 0), ("unknown_source", 1), ("wrong_digest", 1),
        ("wrong_revision", 1), ("old_scorer", 1), ("missing_inputs", 1),
        ("failed_baseline", 1), ("service_error", 1), ("contradictory_answer", 2),
        ("inconsistent_saved_flags", 2), ("malformed_runs", 1),
    ):
        document = copy.deepcopy(original)
        if name in {"pass", "contradictory_answer", "inconsistent_saved_flags"}:
            document["runs"]["candidate"]["response"] = copy.deepcopy(document["runs"]["baseline"]["response"])
            document["runs"]["candidate"]["response"]["trace_id"] = "fixture-independent-candidate"
            document["runs"]["candidate"]["setting"] = True
        if name in {"contradictory_answer", "inconsistent_saved_flags"}:
            document["runs"]["candidate"]["response"]["answer"] = "不是满99减10，实际满199减10。"
        if name == "old_scorer":
            document["verification"]["scoring"]["scorer_sha256"] = "0" * 64
        if name == "missing_inputs":
            document["verification"]["inputs"] = {}
        if name == "failed_baseline":
            document["runs"]["baseline"]["response"]["answer"] = "门槛未知"
        if name == "service_error":
            document["runs"]["candidate"]["response"]["status"] = 503
        if name == "malformed_runs":
            document["runs"] = []
        artifact = directory / (name + ".json")
        artifact.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        command = [sys.executable, "-B", "-m", "evaltrace", "gate", "--input", str(artifact),
                   "--report", str(directory / (name + "-result.json"))]
        if name != "unknown_source":
            digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
            command += ["--expected-sha256", "0" * 64 if name == "wrong_digest" else digest,
                        "--expected-revision", "0" * 40 if name == "wrong_revision" else document["clauseguard_commit"]]
        completed = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=20)
        if completed.returncode != expected:
            raise AssertionError({"scenario": name, "expected": expected,
                                  "exit_code": completed.returncode,
                                  "stderr": completed.stderr.decode("utf-8", errors="replace")})
        result = json.loads((directory / (name + "-result.json")).read_text(encoding="utf-8"))
        if result["exit_code"] != expected:
            raise AssertionError("CLI and report disagree")
        gates.append({"scenario": name, "exit_code": expected, "verdict": result["verdict"]})
    summary = {"contract": business.R023_CONTRACT["version"], "scoring": business.scoring_identity(),
               "origin": "archived responses plus labeled controlled mutations",
               "scoring_cases": scores, "cli_cases": gates, "rejected_mutants": mutants,
               "model_api_requests": 0}
    (directory / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    summary = verify(parser.parse_args().directory.resolve())
    print(json.dumps({"scoring_cases": len(summary["scoring_cases"]),
                      "cli_cases": len(summary["cli_cases"]),
                      "rejected_mutants": len(summary["rejected_mutants"]), "model_api_requests": 0}, indent=2))


if __name__ == "__main__":
    main()
