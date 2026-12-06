"""Deterministic checks for the frozen r023 offline answer contract."""
import hashlib
import json
import re
import unicodedata
from pathlib import Path


R023_CONTRACT = {
    "version": "r023-offline-excerpt-v2",
    "policy_excerpt": "满 99 减 10，每账号限领 1 张，不与品类券叠加。不适用于定制商品。",
    "short_answers": ["满99减10", "满99元减10", "满99减10元", "满99元减10元"],
    "prefixes": [
        "当前未配置生成模型，以下是《coupons》的资料节选，请核对原文：\n\n> ",
        "当前未配置生成模型。找到《coupons》中的资料节选，请核对原文：\n\n> ",
    ],
    "citation": {"title": "coupons", "section": "新客券 NEW10",
                 "document_id": "coupons_2d68704d", "chunk_id": "coupons_2d68704d_00"},
}
R023_CASE = {
    "id": "r023", "query": "NEW10满多少能用",
    "facts": [{"label": "NEW10 满 99 元减 10 元",
               "answer_regex": r"满\s*99\s*(?:元)?\s*减\s*10(?!\d|\.\d)",
               "citations": [{"title": "coupons", "section": "新客券 NEW10"}]}],
}
R023_PROTOCOL = "clauseguard-r023-service-gate-v1"


def normalize_excerpt(text):
    return "".join(unicodedata.normalize("NFKC", text).split())


def scoring_identity():
    root = Path(__file__).resolve().parents[1]
    return {
        "contract_sha256": hashlib.sha256(json.dumps(
            R023_CONTRACT, ensure_ascii=False, sort_keys=True).encode()).hexdigest(),
        "scorer_sha256": hashlib.sha256(Path(__file__).read_text(encoding="utf-8").encode()).hexdigest(),
        "runner_sha256": hashlib.sha256(
            (root / "tools/eval_clauseguard_holdout.py").read_text(encoding="utf-8").encode()).hexdigest(),
    }


def score(response, case):
    body = response.json()
    if not isinstance(body, dict):
        body = {}
    answer = body.get("answer", "")
    citations = body.get("citations", [])
    valid = isinstance(answer, str) and isinstance(citations, list) and all(
        isinstance(item, dict) for item in citations
    )
    if not valid:
        answer, citations = "", []
    cited_sections = {(item.get("title"), item.get("section")) for item in citations}
    facts = [{
        "label": target["label"],
        "in_answer": bool(re.search(target["answer_regex"], answer, re.IGNORECASE)),
        "cited": any((entry["title"], entry["section"]) in cited_sections
                     for entry in target["citations"]),
    } for target in case["facts"]]
    result = {
        "status": response.status_code, "refused": body.get("refused"),
        "answer": answer, "citations": citations, "strategy": body.get("strategy"),
        "token_usage": body.get("token_usage"), "facts": facts,
        "passed": valid and response.status_code == 200 and body.get("refused") is False
        and bool(facts) and all(fact["in_answer"] and fact["cited"] for fact in facts),
    }
    if case["id"] == "r023":
        excerpt = answer
        for prefix in R023_CONTRACT["prefixes"]:
            if answer.startswith(prefix):
                excerpt = answer[len(prefix):]
                break
        accepted = [R023_CONTRACT["policy_excerpt"], *R023_CONTRACT["short_answers"]]
        answer_valid = normalize_excerpt(excerpt) in {normalize_excerpt(item) for item in accepted}
        citation_valid = any(all(item.get(key) == value for key, value in
                                 R023_CONTRACT["citation"].items()) for item in citations)
        result["contract_check"] = {
            "version": R023_CONTRACT["version"], "answer_matches": answer_valid,
            "citation_matches": citation_valid,
        }
        result["passed"] = result["passed"] and answer_valid and citation_valid
    return result


def check_artifact(path, expected_sha256, expected_revision):
    """Rescore saved API responses, using caller-supplied artifact and source references."""
    report = {"verdict": "incomplete", "exit_code": 1,
              "source_verification": "unverified", "responses": {}}
    raw = path.read_bytes()
    report["artifact_sha256"] = hashlib.sha256(raw).hexdigest()
    if not expected_sha256 or not expected_revision:
        report["reason"] = "Caller-supplied artifact SHA-256 and source revision are required."
        return report
    if report["artifact_sha256"] != expected_sha256:
        report["reason"] = "Artifact differs from the caller-supplied SHA-256."
        return report
    document = json.loads(raw)
    if not isinstance(document, dict):
        raise ValueError("Business report must be an object")
    if document.get("clauseguard_commit") != expected_revision:
        report["reason"] = "Source revision differs from the caller reference."
        return report
    from types import SimpleNamespace
    if (document.get("case"), document.get("protocol"), document.get("setting")) != (
        R023_CASE, R023_PROTOCOL, "THRESHOLD_ROUTE_ENABLED",
    ):
        report["reason"] = "Unsupported case, report protocol or setting."
        return report
    verification = document.get("verification", {})
    if not isinstance(verification, dict):
        raise ValueError("Verification must be an object")
    if verification.get("scoring") != scoring_identity():
        report["reason"] = "Scoring identity is missing or differs from this implementation."
        return report
    inputs = verification.get("inputs", {})
    if not isinstance(inputs, dict):
        raise ValueError("Input identities must be an object")
    if not all(isinstance(inputs.get(field), str) and re.fullmatch(r"[0-9a-f]{64}", inputs[field])
               for field in ("policy_sha256", "dependency_lock_sha256")):
        report["reason"] = "Policy or dependency identity is missing."
        return report
    reference = json.loads((Path(__file__).resolve().parents[1] /
                            "examples/r023/gate-input-reference.json").read_text(encoding="utf-8"))
    if inputs != reference["inputs"]:
        report["reason"] = "Policy or dependency differs from the frozen r023 input reference."
        return report
    if document.get("generation") != "offline_extractive":
        report["reason"] = "This contract requires offline extractive generation."
        return report
    runs = document.get("runs", {})
    names = ("baseline", "candidate", "recovery")
    if not isinstance(runs, dict) or any(not isinstance(runs.get(name), dict) for name in names):
        raise ValueError("Three API run objects are required")
    if runs["baseline"].get("setting") is not True or runs["recovery"].get("setting") is not True:
        report["reason"] = "Known-good controls require the threshold setting."
        return report
    if type(runs.get("candidate", {}).get("setting")) is not bool:
        report["reason"] = "Candidate setting is missing."
        return report
    for name in names:
        saved = runs.get(name, {}).get("response", {})
        if not isinstance(saved, dict) or not isinstance(saved.get("trace_id"), str) or not saved["trace_id"]:
            report["reason"] = "An API response or its trace ID is missing."
            return report
        report["responses"][name] = score(SimpleNamespace(
            status_code=saved.get("status"), json=lambda saved=saved: saved), R023_CASE)
    if len({runs[name]["response"]["trace_id"] for name in names}) != 3:
        report["reason"] = "Independent API calls require distinct trace IDs."
        return report
    verdict, reason, code = gate_outcome(*(report["responses"][name] for name in names))
    report.update(verdict=verdict, reason=reason, exit_code=code,
                  source_verification="matched_caller_references",
                  scoring=scoring_identity(), inputs=inputs,
                  clauseguard_commit=expected_revision,
                  origin=document.get("origin", "unspecified"))
    return report


def gate_outcome(baseline, candidate, recovery):
    responses = (baseline, candidate, recovery)
    if any(row["status"] != 200 or not isinstance(row["refused"], bool) for row in responses):
        return "incomplete", "The endpoint did not return valid responses for every run.", 1
    if not baseline["passed"] or not recovery["passed"]:
        return "incomplete", "A known-good baseline or recovery failed the contract.", 1
    if any(baseline[field] != recovery[field] for field in ("answer", "citations", "strategy")):
        return "incomplete", "The recovery response did not match the baseline.", 1
    if candidate["passed"]:
        return "pass", "The candidate met the answer and citation requirements.", 0
    return "regression", "The candidate failed and the known-good controls passed.", 2
