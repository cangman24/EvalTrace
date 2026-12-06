"""Reproduce r023's answer-chunk regression and measure the full rerun."""
import argparse
import asyncio
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evaltrace.batch import compare_runs, index_cases
from export_adaptive_rag import capture, write_json

CASE = "r023"
SENTINEL = "r065"
ANSWER = re.compile(r"满\s*99\s*减\s*10")
IDENTIFIER = re.compile(r"\bNEW10\b", re.IGNORECASE)


def answer_ids(case, stage):
    return [chunk["chunk_id"] for chunk in case["chunk_trace"][stage]
            if IDENTIFIER.search(chunk["section"] or "") and ANSWER.search(chunk["text"])]


def hit(case):
    return bool(set(case["gold_doc_ids"]).intersection(case["post_rerank"][:1]))


async def evaluate(source, directory):
    directory.mkdir(parents=True, exist_ok=False)
    old = await capture(source, batch=True, threshold_route=False, inspect_case_id=CASE)
    new = await capture(source, batch=True, threshold_route=True, inspect_case_id=CASE)
    old["run_id"], new["run_id"] = "r023-original", "r023-threshold-route"
    write_json(directory / "baseline.json", old)
    write_json(directory / "repaired.json", new)

    before, after = index_cases(old), index_cases(new)
    if set(before) != set(after) or len(before) != 65:
        raise ValueError("Expected the same 65 benchmark queries in both runs")
    comparison = compare_runs(old, new, allowed_changes=("threshold_route",))
    reverse = compare_runs(new, old, allowed_changes=("threshold_route",))
    write_json(directory / "comparison.json", comparison)
    write_json(directory / "rollback-comparison.json", reverse)
    if not comparison["comparable"] or not reverse["comparable"]:
        raise ValueError("Uncontrolled pipeline change")

    target_before, target_after = before[CASE], after[CASE]
    indexed = answer_ids(target_before, "indexed_gold")
    retrieved = answer_ids(target_after, "pre_rerank")
    final = answer_ids(target_after, "post_rerank")

    failures = []
    if (len(indexed) != 1 or answer_ids(target_before, "pre_rerank") or hit(target_before)
            or not set(target_before["gold_doc_ids"]).intersection(target_before["pre_rerank"])):
        failures.append("Old run did not reproduce the known wrong-section case")
    if retrieved != indexed or final != indexed or not hit(target_after):
        failures.append("Repair did not recover the labeled answer chunk")
    if target_after["chunk_trace"]["post_rerank"][0]["chunk_id"] not in final:
        failures.append("Answer chunk did not rank first")
    if after[SENTINEL] != before[SENTINEL]:
        failures.append("Promotion changed the r065 eligibility and stacking query")
    gains = sorted(key for key in before if not hit(before[key]) and hit(after[key]))
    losses = sorted(key for key in before if hit(before[key]) and not hit(after[key]))
    if losses or comparison["counts"]["insufficient_evidence"]:
        failures.append("Batch contains document Hit@1 losses or incomparable case evidence")
    rollback = next((row for row in reverse["findings"] if row["case_id"] == CASE), None)
    if not rollback or rollback["verdict"] != "regression" or rollback["stage"] is not None:
        failures.append("Expected rollback regression with unresolved document-level stage")

    report = {
        "case_id": CASE,
        "query": target_before["query"],
        "dataset_sha256": old["dataset_sha256"],
        "corpus_sha256": old["corpus_sha256"],
        "change": comparison["differences"],
        "answer_chunk_ids": indexed,
        "before": {"document_hit_at_1": hit(target_before),
                   "answer_in_candidates": answer_ids(target_before, "pre_rerank"),
                   "answer_in_result": answer_ids(target_before, "post_rerank"),
                   "first_chunk": target_before["chunk_trace"]["post_rerank"][0]},
        "after": {"document_hit_at_1": hit(target_after),
                  "answer_in_candidates": retrieved, "answer_in_result": final,
                  "first_chunk": target_after["chunk_trace"]["post_rerank"][0]},
        "batch": {"size": len(before), "before_hits": sum(map(hit, before.values())),
                  "after_hits": sum(map(hit, after.values())), "gains": gains, "losses": losses,
                  "changed_rankings": sorted(key for key in before
                                             if before[key]["post_rerank"] != after[key]["post_rerank"])},
        "rollback": {"verdict": rollback["verdict"], "stage": rollback["stage"],
                     "reason": rollback.get("reason")} if rollback else None,
        "failures": failures, "api_requests": 0,
    }
    write_json(directory / "verification.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if failures:
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--directory", type=Path, required=True)
    args = parser.parse_args()
    asyncio.run(evaluate(args.source.resolve(), args.directory.resolve()))


if __name__ == "__main__":
    main()
