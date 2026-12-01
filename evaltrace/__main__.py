import argparse
import json
from pathlib import Path

from evaltrace.batch import compare_runs
from evaltrace.report import render_markdown


def compare(baseline, candidate):
    identity = ("case_id", "query", "gold_doc_ids", "pipeline")
    for field in identity:
        if field not in baseline or field not in candidate or baseline[field] != candidate[field]:
            raise ValueError(f"Traces must have matching {field}")

    gold_ids = baseline["gold_doc_ids"]
    if not isinstance(gold_ids, list) or len(gold_ids) != 1 or not isinstance(gold_ids[0], str) or not gold_ids[0]:
        raise ValueError("Round 1 expects one nonempty gold document ID")

    evidence = {}
    missing = []
    for name, trace in (("baseline", baseline), ("candidate", candidate)):
        evidence[name] = {}
        for field in ("pre_rerank", "post_rerank"):
            documents = trace.get(field)
            evidence[name][field] = documents
            if not isinstance(documents, list) or not all(isinstance(doc, str) for doc in documents):
                missing.append(f"{name}.{field}")
        if not any(field.startswith(f"{name}.") for field in missing):
            if not set(trace["post_rerank"]).issubset(trace["pre_rerank"]):
                raise ValueError(f"{name}: reranked documents must come from the input candidates")

    gold = gold_ids[0]
    if missing:
        verdict, stage = "insufficient_evidence", None
    elif gold in baseline["post_rerank"] and gold not in candidate["pre_rerank"]:
        verdict, stage = "regression_observed", "retrieval"
    else:
        verdict, stage = "no_retrieval_loss_established", None

    return {
        "case_id": baseline["case_id"],
        "gold_doc_id": gold,
        "candidate_origin": candidate.get("origin"),
        "verdict": verdict,
        "stage": stage,
        "evidence": evidence,
        "missing_evidence": missing,
    }


def main():
    parser = argparse.ArgumentParser(description="Compare one retrieval trace pair.")
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("compare")
    command.add_argument("--baseline", type=Path, required=True)
    command.add_argument("--candidate", type=Path, required=True)
    batch = commands.add_parser("compare-batch", help="Compare two runs by document-level Hit@1")
    batch.add_argument("--baseline", type=Path, required=True)
    batch.add_argument("--candidate", type=Path, required=True)
    batch.add_argument("--allow-change", action="append", default=[], metavar="PIPELINE_FIELD")
    batch.add_argument("--markdown", type=Path, help="Write a Chinese Markdown evidence report")
    args = parser.parse_args()
    if args.command == "compare-batch" and args.markdown:
        if args.markdown.resolve() in {args.baseline.resolve(), args.candidate.resolve()}:
            parser.error("The Markdown report must not overwrite either input trace")
    try:
        baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
        candidate = json.loads(args.candidate.read_text(encoding="utf-8"))
        if not isinstance(baseline, dict) or not isinstance(candidate, dict):
            raise ValueError("Both traces must be JSON objects")
        if args.command == "compare-batch":
            result = compare_runs(baseline, candidate, allowed_changes=args.allow_change)
            if args.markdown:
                markdown = render_markdown(result, baseline, candidate)
                args.markdown.parent.mkdir(parents=True, exist_ok=True)
                args.markdown.write_text(markdown, encoding="utf-8")
        else:
            result = compare(baseline, candidate)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
