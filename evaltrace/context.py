"""Check exact gold-chunk coverage at an observed generation input boundary."""
import re

METRIC = "gold_chunk_coverage_at_generation_input"
FIELDS = ("chunk_id", "doc_id", "clause_id", "policy_version", "content_sha256")


def chunks(value):
    if not isinstance(value, list):
        raise ValueError("missing_chunk_list")
    identities = {}
    for item in value:
        if not isinstance(item, dict) or set(item) != set(FIELDS):
            raise ValueError("invalid_chunk_identity")
        if any(not isinstance(item[k], str) or not item[k] for k in FIELDS):
            raise ValueError("invalid_chunk_identity")
        if not re.fullmatch(r"[0-9a-f]{64}", item["content_sha256"]):
            raise ValueError("invalid_content_digest")
        if item["chunk_id"] in identities:
            raise ValueError("duplicate_chunk_identity")
        identities[item["chunk_id"]] = item
    return identities


def inspect(run, case):
    indexed = chunks(case.get("indexed_chunks"))
    gold = chunks(case.get("gold_chunks"))
    ranked = chunks(case.get("reranked_chunks"))
    observation = case.get("generation_context")
    if not isinstance(observation, dict):
        raise ValueError("generation_context_unobserved")
    for key, expected in (("run_id", run["run_id"]), ("case_id", case["case_id"]),
                          ("query", case.get("query")), ("trace_id", case.get("trace_id"))):
        if not expected or observation.get(key) != expected:
            raise ValueError("context_binding_mismatch")
    if observation.get("boundary") != "offline_answer_input":
        raise ValueError("unsupported_generation_boundary")
    context = chunks(observation.get("chunks"))
    if not gold:
        raise ValueError("gold_missing")
    for collection in (gold, ranked, context):
        if any(indexed.get(key) != item for key, item in collection.items()):
            raise ValueError("chunk_not_in_recorded_index")
    return gold, ranked, context


def compare_context(case_id, baseline_run, candidate_run, baseline, candidate):
    result = {"case_id": case_id, "verdict": "insufficient_evidence", "stage": None}
    if baseline is None or candidate is None:
        return {**result, "reason": "case_missing_from_one_run"}
    try:
        old_gold, old_ranked, old_context = inspect(baseline_run, baseline)
        gold, ranked, context = inspect(candidate_run, candidate)
        if old_gold != gold or not baseline.get("query") or baseline["query"] != candidate.get("query"):
            raise ValueError("query_or_gold_mismatch")
    except ValueError as exc:
        return {**result, "reason": str(exc)}
    before = set(gold).issubset(old_context)
    after = set(gold).issubset(context)
    result.update(verdict="unchanged" if before == after else "regression" if before else "improvement",
                  baseline_context_coverage=before, candidate_context_coverage=after,
                  gold_chunk_ids=list(gold),
                  evidence={"baseline_reranked": list(old_ranked), "candidate_reranked": list(ranked),
                            "baseline_context": list(old_context), "candidate_context": list(context)})
    if before and not after and set(gold).issubset(ranked):
        result["stage"] = "context_assembly"
    return result
