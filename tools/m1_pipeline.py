"""Run an actual r002 retrieval pipeline and enforce its Hit@1 regression gate."""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path

from export_adaptive_rag import capture
from complete_local_rerun import source_fingerprint


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


async def evaluate(source, config, directory, event_id):
    mode = json.loads(config.read_text(encoding="utf-8-sig"))["reranker"]
    if mode not in {"lexical", "lexical-ascending"}:
        raise ValueError("Unsupported pipeline configuration")
    directory.mkdir(parents=True, exist_ok=False)
    runs = {}
    for name, selected in (("baseline", "lexical"), ("candidate", mode)):
        run = await capture(source, batch=True, reranker_mode=selected)
        run["cases"] = [case for case in run["cases"] if case["case_id"] == "r002"]
        run["run_id"] = event_id + "-" + name
        run["controlled_change"] = {"reranker": selected}
        write(directory / (name + ".json"), run)
        runs[name] = run
    gold = set(runs["baseline"]["cases"][0]["gold_doc_ids"])
    hit = {name: bool(gold.intersection(run["cases"][0]["post_rerank"][:1]))
           for name, run in runs.items()}
    regression = hit["baseline"] and not hit["candidate"]
    event = {
        "event_id": event_id, "case_id": "r002", "comparison_mode": mode,
        "repository": os.getenv("GITHUB_REPOSITORY", "local"),
        "run_id": os.getenv("GITHUB_RUN_ID", "local"),
        "commit": os.getenv("GITHUB_SHA", "local"),
        "source_sha256": source_fingerprint(source),
        "config_sha256": hashlib.sha256(config.read_bytes()).hexdigest(),
        "controlled_fault": mode == "lexical-ascending",
        "baseline_sha256": hashlib.sha256((directory / "baseline.json").read_bytes()).hexdigest(),
        "candidate_sha256": hashlib.sha256((directory / "candidate.json").read_bytes()).hexdigest(),
        "hit_at_1": hit, "regression": regression,
    }
    write(directory / "event.json", event)
    print(json.dumps(event, indent=2))
    if os.getenv("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
            stream.write("regression=" + str(regression).lower() + "\n")
    return regression


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=Path("examples/m1/pipeline.json"))
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--event-id", default=os.getenv("GITHUB_RUN_ID", "local-r002"))
    args = parser.parse_args()
    failed = asyncio.run(evaluate(args.source.resolve(), args.config, args.directory, args.event_id))
    raise SystemExit(2 if failed else 0)


if __name__ == "__main__":
    main()
