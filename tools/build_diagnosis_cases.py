"""Build 15 labeled fault-injection cases from an observed RAG evaluation."""
import argparse
import copy
import hashlib
import json
from pathlib import Path

SMOKE_IDS = {"r001", "r002", "r003", "r004"}
SCENARIOS = ("retrieval", "reranking", "unresolved", "no_regression", "insufficient_evidence")


def build_suite(run):
    if run.get("origin") != "observed":
        raise ValueError("The source must be an observed run")
    eligible = sorted((
        case for case in run["cases"]
        if case["case_id"] not in SMOKE_IDS
        and case["post_rerank"]
        and case["post_rerank"][0] in case["gold_doc_ids"]
        and any(doc not in case["gold_doc_ids"] for doc in case["post_rerank"])
        and len(case["pre_rerank_chunks"]) > 1
    ), key=lambda case: case["case_id"])
    if len(eligible) < 15:
        raise ValueError("At least 15 eligible cases are required")
    baseline = copy.deepcopy(run)
    baseline["run_id"] += "-diagnosis15-baseline"
    baseline["cases"] = copy.deepcopy(eligible[:15])
    candidate = copy.deepcopy(baseline)
    candidate.update(run_id=run["run_id"] + "-diagnosis15-injected", origin="fault_injected")
    labels, manifest = {}, []
    for index, case in enumerate(candidate["cases"]):
        scenario = SCENARIOS[index // 3]
        gold = set(case["gold_doc_ids"])
        action = "preserve the observed trace"
        if scenario == "retrieval":
            case["pre_rerank_chunks"] = [
                chunk for chunk in case["pre_rerank_chunks"] if chunk["doc_id"] not in gold
            ]
            case["pre_rerank"] = [doc for doc in case["pre_rerank"] if doc not in gold]
            case["post_rerank"] = [doc for doc in case["post_rerank"] if doc not in gold]
            action = "remove all gold documents from the recorded candidates and final ranking"
        elif scenario in {"reranking", "unresolved"}:
            case["post_rerank"].sort(key=lambda doc: doc in gold)
            action = "move nongold documents ahead of gold documents in the recorded final ranking"
            if scenario == "unresolved":
                case["pre_rerank_chunks"].reverse()
                case["pre_rerank"] = list(dict.fromkeys(
                    chunk["doc_id"] for chunk in case["pre_rerank_chunks"]
                ))
                action += "; reverse the recorded reranker input"
        elif scenario == "insufficient_evidence":
            case.pop("pre_rerank_chunks")
            action = "remove the reranker-input chunk record"
        labels[case["case_id"]] = scenario
        manifest.append({"case_id": case["case_id"], "expected": scenario, "action": action})
    return baseline, candidate, labels, manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--observed-run", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        source = args.observed_run.read_bytes()
        run = json.loads(source)
        baseline, candidate, labels, cases = build_suite(run)
        outputs = {
            "baseline.json": baseline,
            "candidate.json": candidate,
            "labels.json": labels,
            "manifest.json": {
                "source_sha256": hashlib.sha256(source).hexdigest(),
                "source_run_id": run["run_id"],
                "label_origin": "scenario_design",
                "purpose": "development_fault_injection",
                "excluded_smoke_ids": sorted(SMOKE_IDS),
                "cases": cases,
            },
        }
        if args.observed_run.resolve() in {
            (args.output_dir / name).resolve() for name in outputs
        }:
            raise ValueError("Output must not overwrite the observed input")
        args.output_dir.mkdir(parents=True, exist_ok=True)
        for name, data in outputs.items():
            (args.output_dir / name).write_text(
                json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
