"""Read-only follow-up: inspect n03 after reranking and reference expansion."""

import argparse
import hashlib
import json
from pathlib import Path
from unittest.mock import patch

from eval_clauseguard_holdout import ROOT, snapshot_of
from investigate_h022 import observe
from probe_h022 import digest, frozen_suite, validate_policy


def inspect(source):
    suite = frozen_suite()
    case = next(row for row in suite["cases"] if row["id"] == "n03")
    protocol = {
        **case,
        "case_id": case["id"],
        "policy_version": suite["policy_version"],
    }
    expansion, generation = [], []
    with snapshot_of(source, suite["candidate_revision"]) as snapshot:
        inputs = validate_policy(snapshot, suite)
        from app.retrieval.hybrid import HybridRetriever
        from app.agents.nodes import generate

        expand = HybridRetriever.expand_clause_references
        offline_answer = generate._offline_answer

        def record_expand(self, chunks, *, limit=6, max_depth=2):
            result = expand(self, chunks, limit=limit, max_depth=max_depth)
            expansion.append(
                {
                    "input": [c.clause_id for c in chunks],
                    "output": [c.clause_id for c in result],
                    "limit": limit,
                    "max_depth": max_depth,
                }
            )
            return result

        def record_generation(state):
            generation.append(
                [c.clause_id for c in state.get("retrieved_chunks") or []]
            )
            return offline_answer(state)

        with (
            patch.object(HybridRetriever, "expand_clause_references", record_expand),
            patch.object(generate, "_offline_answer", record_generation),
        ):
            observation = observe(snapshot, protocol, "")
    if observation["response"]["body"]["token_usage"]["total_tokens"] != 0:
        raise ValueError("Expected an offline response")
    return {
        "kind": "post-hoc read-only follow-up; excluded from the frozen 32-call result",
        "source_commit": suite["candidate_revision"],
        "case_id": case["id"],
        "suite_sha256": digest(ROOT / "examples/h022-probe-v1/cases.json"),
        "inspector_sha256": hashlib.sha256(
            Path(__file__).read_text(encoding="utf-8").encode()
        ).hexdigest(),
        "inputs": inputs,
        "expansion": expansion,
        "generation_input": generation,
        "observation": observation,
        "verification": {
            "completed_api_responses": 1,
            "model_api_requests": 0,
            "business_behavior_modified": False,
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a new output path")
    report = inspect(args.source.resolve())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "expansion": report["expansion"],
                "generation_input": report["generation_input"],
                "passed": report["observation"]["response"]["passed"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
