"""Verify two real adapters and three strategies with zero model API calls."""
import argparse
import asyncio
import json
from pathlib import Path

from m2_adapters import produce
from evaltrace.investigator import investigate


async def verify(source, directory):
    documents = await produce(source, directory / "bundles")
    results = []
    for name, document in documents.items():
        expected_component = name.rsplit("-", 1)[1]
        for strategy in ("rule", "single_prompt", "multi_step"):
            report = await investigate(document, strategy)
            claim = report["claims"][0]
            if claim["cause"] != expected_component + "_change":
                raise AssertionError(f"Unexpected supported cause in {name}")
            expected_stage = "retrieval" if expected_component == "index" else "reranking"
            if claim["stage"] != expected_stage:
                raise AssertionError("Unexpected stage")
            if report["execution"].get("error") or report["execution"]["api_requests"]:
                raise AssertionError("Offline integration failed or attempted an API call")
            if strategy == "multi_step" and report["execution"]["tool_calls"] != ["read_trace", "read_changes", "read_replay"]:
                raise AssertionError("Evidence tool chain was not exercised")
            (directory / (name + "-" + strategy + ".json")).write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            results.append({"bundle": name, "strategy": strategy, "stage": claim["stage"],
                            "cause": claim["cause"], "execution": report["execution"]})
    summary = {"adapters": ["adaptive-rag", "sqlite-fts5"], "controlled_bundles": 5,
               "strategy_runs": len(results), "purpose": "offline integration acceptance",
               "model_quality_measured": False, "api_requests": 0, "results": results}
    (directory / "verification.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in summary.items() if key != "results"}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--directory", type=Path, required=True)
    args = parser.parse_args()
    if args.directory.exists():
        parser.error("Use a fresh directory to preserve previous evidence")
    args.directory.mkdir(parents=True)
    asyncio.run(verify(args.source.resolve(), args.directory.resolve()))


if __name__ == "__main__":
    main()
