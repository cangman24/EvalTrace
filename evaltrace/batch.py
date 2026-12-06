"""Compare document-level Hit@1 across two retrieval runs."""

def compare_runs(baseline, candidate, *, allowed_changes=()):
    left = index_cases(baseline)
    right = index_cases(candidate)
    differences = []
    for field in ("dataset_sha256", "corpus_sha256"):
        if baseline[field] != candidate[field]:
            differences.append(difference(field, baseline[field], candidate[field], False))

    old_pipeline = baseline["pipeline"]
    new_pipeline = candidate["pipeline"]
    unknown = set(allowed_changes) - (old_pipeline.keys() & new_pipeline.keys())
    if unknown:
        raise ValueError(f"Unknown allowed pipeline fields: {', '.join(sorted(unknown))}")
    for field in sorted(old_pipeline.keys() | new_pipeline.keys()):
        if field not in old_pipeline or field not in new_pipeline or old_pipeline[field] != new_pipeline[field]:
            allowed = field in allowed_changes and field in old_pipeline and field in new_pipeline
            differences.append(difference(f"pipeline.{field}", old_pipeline.get(field), new_pipeline.get(field), allowed))

    comparable = all(item["allowed"] for item in differences)
    counts = dict(regression=0, improvement=0, unchanged=0, insufficient_evidence=0)
    findings = []
    if comparable:
        for case_id in sorted(left.keys() | right.keys()):
            finding = compare_case(case_id, left.get(case_id), right.get(case_id))
            counts[finding["verdict"]] += 1
            if finding["verdict"] in {"regression", "insufficient_evidence"}:
                findings.append(finding)

    return {
        "baseline": {"run_id": baseline["run_id"], "origin": baseline["origin"], "cases": len(left)},
        "candidate": {"run_id": candidate["run_id"], "origin": candidate["origin"], "cases": len(right)},
        "comparable": comparable,
        "differences": differences,
        "metric": "hit_at_1",
        "counts": counts if comparable else None,
        "findings": findings,
    }


def difference(field, baseline, candidate, allowed):
    return {"field": field, "baseline": baseline, "candidate": candidate, "allowed": allowed}


def index_cases(run):
    for field in ("run_id", "origin", "dataset_sha256", "corpus_sha256"):
        if not isinstance(run.get(field), str) or not run[field]:
            raise ValueError(f"Run requires a nonempty {field}")
    if not isinstance(run.get("pipeline"), dict) or not run["pipeline"]:
        raise ValueError("Run requires a nonempty pipeline object")
    if not isinstance(run.get("cases"), list) or not run["cases"]:
        raise ValueError("Run requires a nonempty cases list")

    indexed = {}
    for case in run["cases"]:
        if not isinstance(case, dict) or not isinstance(case.get("case_id"), str) or not case["case_id"]:
            raise ValueError("Each case requires a nonempty case_id")
        case_id = case["case_id"]
        if case_id in indexed:
            raise ValueError(f"Duplicate case_id: {case_id}")
        indexed[case_id] = case
    return indexed


def compare_case(case_id, baseline, candidate):
    result = {"case_id": case_id, "verdict": "insufficient_evidence", "stage": None}
    if baseline is None or candidate is None:
        return {**result, "reason": "case_missing_from_one_run"}

    for trace in (baseline, candidate):
        if not all(
            isinstance(trace.get(field), list) and all(isinstance(value, str) for value in trace[field])
            for field in ("gold_doc_ids", "pre_rerank", "post_rerank")
        ):
            return {**result, "reason": "missing_or_invalid_trace_lists"}
        chunks = trace.get("pre_rerank_chunks")
        if not isinstance(chunks, list) or not all(
            isinstance(chunk, dict)
            and isinstance(chunk.get("chunk_id"), str)
            and isinstance(chunk.get("doc_id"), str)
            for chunk in chunks
        ):
            return {**result, "reason": "missing_or_invalid_chunk_evidence"}
        input_docs = list(dict.fromkeys(chunk["doc_id"] for chunk in chunks))
        if (
            not trace["gold_doc_ids"]
            or input_docs != trace["pre_rerank"]
            or not set(trace["post_rerank"]).issubset(input_docs)
        ):
            return {**result, "reason": "inconsistent_trace"}
    gold = set(baseline["gold_doc_ids"])
    if gold != set(candidate["gold_doc_ids"]) or not baseline.get("query") or baseline["query"] != candidate.get("query"):
        return {**result, "reason": "query_or_gold_mismatch"}

    before = bool(gold.intersection(baseline["post_rerank"][:1]))
    after = bool(gold.intersection(candidate["post_rerank"][:1]))
    result["verdict"] = "unchanged" if before == after else ("regression" if before else "improvement")
    if result["verdict"] != "regression":
        return result

    if gold.isdisjoint(candidate["pre_rerank"]):
        result["stage"] = "retrieval"
    elif (
        baseline["pre_rerank_chunks"]
        and baseline["pre_rerank_chunks"] == candidate["pre_rerank_chunks"]
        and baseline["pre_rerank"] == candidate["pre_rerank"]
    ):
        result["stage"] = "reranking"

    result.update(
        gold_doc_ids=sorted(gold),
        baseline_hit_at_1=before,
        candidate_hit_at_1=after,
        evidence={
            side: {field: trace[field] for field in ("pre_rerank", "post_rerank", "pre_rerank_chunks")}
            for side, trace in (("baseline", baseline), ("candidate", candidate))
        },
    )
    if result["stage"] is None:
        result["reason"] = "rerank_inputs_changed_or_unavailable"
    return result
