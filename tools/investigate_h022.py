"""Inspect a known API failure and replay one internal search-query change."""

import argparse
import hashlib
import json
from importlib.metadata import version
from pathlib import Path
import platform
import subprocess
import time
from unittest.mock import patch

from eval_clauseguard_holdout import ROOT, snapshot_of
import travel_hotel_case
from evaltrace.business import normalize_excerpt

PROTOCOL = ROOT / "examples/h022/protocol.json"


def assess(response, protocol):
    body = response.json()
    statement = normalize_excerpt(protocol["required_statement"])
    cited = any(
        c.get("clause_id") == protocol["required_clause"]
        and c.get("policy_version") == protocol["policy_version"]
        for c in body.get("citations", [])
    )
    present = statement in normalize_excerpt(body.get("answer", ""))
    return {
        "status": response.status_code,
        "body": body,
        "trace_id": response.headers.get("x-trace-id"),
        "statement_present": present,
        "policy_cited": cited,
        "passed": response.status_code == 200
        and body.get("refused") is False
        and body.get("error_code") is None
        and body.get("pending_action") is None
        and present
        and cited,
    }


def observe(snapshot, protocol, addition):
    from app.retrieval.bm25 import BM25Retriever
    from app.retrieval.hybrid import HybridRetriever
    from app.retrieval.reranker import DocumentReranker
    from app.agents.nodes import retrieval as node

    trace = {"indexed_target": [], "full_bm25": [], "retrieval": [], "reranking": []}
    build, retrieve, rerank = (
        BM25Retriever.build,
        HybridRetriever.retrieve,
        DocumentReranker.rerank,
    )
    normalize = node.normalize_travel_query

    def record_build(self, corpus):
        build(self, corpus)
        trace["indexed_target"] = [
            c.model_dump(mode="json")
            for c in corpus
            if c.clause_id == protocol["required_clause"]
        ]
        trace["full_bm25"] = [
            c.clause_id for c in self.search(protocol["query"], top_k=len(corpus))
        ]

    async def record_retrieve(self, query, *, top_k):
        result = await retrieve(self, query, top_k=top_k)
        trace["retrieval"].append(
            {
                "query": query,
                "top_k": top_k,
                "dense_enabled": self.dense_enabled,
                "clauses": [c.clause_id for c in result],
            }
        )
        return result

    async def record_rerank(self, query, chunks, *, top_n):
        result = await rerank(self, query, chunks, top_n=top_n)
        trace["reranking"].append(
            {
                "query": query,
                "top_n": top_n,
                "input": [c.clause_id for c in chunks],
                "output": [c.clause_id for c in result],
            }
        )
        return result

    def search_text(query):
        return normalize(query) + addition

    def score(response, case):
        result = assess(response, protocol)
        expected = {
            (c["document_id"], c["chunk_id"], c["clause_id"], c["policy_version"])
            for c in trace["indexed_target"]
        }
        result["citation_matches_index"] = any(
            tuple(
                c.get(key)
                for key in ("document_id", "chunk_id", "clause_id", "policy_version")
            )
            in expected
            for c in result["body"].get("citations", [])
        )
        result["passed"] = result["passed"] and result["citation_matches_index"]
        return result

    with (
        patch.object(BM25Retriever, "build", record_build),
        patch.object(HybridRetriever, "retrieve", record_retrieve),
        patch.object(DocumentReranker, "rerank", record_rerank),
        patch.object(node, "normalize_travel_query", search_text),
        patch.object(travel_hotel_case, "score", score),
    ):
        case = {"id": protocol["case_id"], "query": protocol["query"]}
        response = travel_hotel_case.evaluate(
            snapshot, [case], False, include_trace=True
        )[case["id"]]
    return {"addition": addition, "response": response, "trace": trace}


def investigate(source, revision):
    started = time.perf_counter()
    protocol = json.loads(PROTOCOL.read_text(encoding="utf-8"))
    commit = subprocess.check_output(
        [
            "git",
            "-C",
            str(source),
            "rev-parse",
            "--verify",
            "--end-of-options",
            revision + "^{commit}",
        ],
        text=True,
    ).strip()
    with snapshot_of(source, commit) as snapshot:
        rows = [
            json.loads(line)
            for line in (snapshot / "eval/dataset/travel_holdout.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        (row,) = [r for r in rows if r["id"] == protocol["case_id"]]
        if row["query"] != protocol["query"]:
            raise ValueError("The recorded question changed")
        policy = snapshot / "data/policies/travel/travel_exceptions.md"
        if normalize_excerpt(protocol["required_statement"]) not in normalize_excerpt(
            policy.read_text(encoding="utf-8")
        ):
            raise ValueError("The required statement is absent from policy")
        identities = {
            "policy_sha256": hashlib.sha256(policy.read_bytes()).hexdigest(),
            "policy_files": {
                p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(policy.parent.glob("*.md"))
            },
            "dataset_sha256": hashlib.sha256(
                (snapshot / "eval/dataset/travel_holdout.jsonl").read_bytes()
            ).hexdigest(),
            "dependency_lock_sha256": hashlib.sha256(
                (snapshot / "uv.lock").read_bytes()
            ).hexdigest(),
        }
        runs = {
            name: observe(
                snapshot,
                protocol,
                protocol["query_addition"] if name == "query_vocabulary" else "",
            )
            for name in protocol["sequence"]
        }
    baseline, changed, restored = (runs[name] for name in protocol["sequence"])
    target = protocol["required_clause"]
    candidate_missing = bool(baseline["trace"]["retrieval"]) and all(
        target not in call["clauses"] for call in baseline["trace"]["retrieval"]
    )
    restoration_matches = (
        baseline["response"]["body"]["answer"] == restored["response"]["body"]["answer"]
        and baseline["response"]["body"]["citations"]
        == restored["response"]["body"]["citations"]
    )
    supported = (
        not baseline["response"]["passed"]
        and changed["response"]["passed"]
        and restoration_matches
    )
    traces = [run["response"]["trace_id"] for run in runs.values()]
    if len(set(traces)) != 3 or any(not t for t in traces):
        raise ValueError("Independent API calls require distinct trace IDs")
    tokens = [
        run["response"]["body"].get("token_usage", {}).get("total_tokens")
        for run in runs.values()
    ]
    if any(count != 0 for count in tokens):
        raise ValueError("This experiment requires offline extractive answers")
    return {
        "protocol": protocol,
        "source_commit": commit,
        "inputs": identities,
        "environment": {
            "python": platform.python_version(),
            "system": platform.system(),
            "packages": {
                name: version(name)
                for name in (
                    "fastapi",
                    "httpx",
                    "pydantic",
                    "langgraph",
                    "jieba",
                    "rank-bm25",
                )
            },
        },
        "elapsed_seconds": round(time.perf_counter() - started, 3),
        "investigator_sha256": hashlib.sha256(
            Path(__file__).read_text(encoding="utf-8").encode()
        ).hexdigest(),
        "runs": runs,
        "initial_stage": None,
        "supported_stage": "retrieval"
        if candidate_missing and baseline["trace"]["indexed_target"]
        else None,
        "query_change_supported": supported,
        "restoration_matches": restoration_matches,
        "verification": {
            "api_calls": 3,
            "independent_trace_ids": 3,
            "model_api_requests": 0,
            "human_efficiency_measured": False,
            "model_gain_measured": False,
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument(
        "--revision",
        default=json.loads(PROTOCOL.read_text(encoding="utf-8"))[
            "clauseguard_revision"
        ],
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a new output path")
    result = investigate(args.source.resolve(), args.revision)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "source_commit": result["source_commit"],
                "stage": result["supported_stage"],
                "query_change_supported": result["query_change_supported"],
                "checks": {
                    name: run["response"]["passed"]
                    for name, run in result["runs"].items()
                },
                "verification": result["verification"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
