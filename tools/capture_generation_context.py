"""Observe n03 generation input and produce protocol 1.1 bundles without edits."""
import argparse
import hashlib
import json
from importlib.metadata import version
from pathlib import Path
import platform
import subprocess
import sys
from unittest.mock import patch

from eval_clauseguard_holdout import ROOT, snapshot_of
from investigate_h022 import observe
from probe_h022 import frozen_suite, validate_policy
from evaltrace.context import METRIC
from evaltrace.protocol import digest, diagnose, evidence, markdown

VERSIONS = {"baseline": "68e52777a90b71b901fa7ed70f9758b8331e5ae5",
            "regressed": "1d978a6ee9a557aad73360a53c42a0abf7b37be5",
            "repaired": "f99adefa86e40a6974dfabddb1f4a47319ba8862"}


def ref(chunk):
    return {"chunk_id": chunk.chunk_id, "doc_id": chunk.document_id,
            "clause_id": chunk.clause_id, "policy_version": chunk.policy_version,
            "content_sha256": hashlib.sha256(chunk.content.encode()).hexdigest()}


def capture(source, revision, label, *, case_id="n03", include_rerank=False):
    suite = frozen_suite()
    row = next(case for case in suite["cases"] if case["id"] == case_id)
    protocol = {**row, "case_id": row["id"], "policy_version": suite["policy_version"]}
    indexed, ranked, contexts = [], [], []
    rank_calls = []
    with snapshot_of(source, revision) as snapshot:
        inputs = validate_policy(snapshot, suite)
        from app.retrieval.bm25 import BM25Retriever
        from app.retrieval.reranker import DocumentReranker
        from app.agents.nodes import generate
        build, rerank, answer = BM25Retriever.build, DocumentReranker.rerank, generate._offline_answer

        def record_build(self, corpus):
            build(self, corpus)
            indexed.extend(ref(c) for c in corpus)

        async def record_rank(self, query, chunks, *, top_n):
            rank_calls.append({"ranking_query": query, "top_n": top_n,
                               "input_chunks": [ref(c) for c in chunks]})
            result = await rerank(self, query, chunks, top_n=top_n)
            ranked.append([ref(c) for c in result])
            return result

        def record_context(state):
            if state["user_query"] != row["query"]:
                raise ValueError("Generation query mismatch")
            # _offline_answer consumes chunks[:6] in the travel excerpt path.
            contexts.append([ref(c) for c in (state.get("retrieved_chunks") or [])[:6]])
            return answer(state)

        with patch.object(BM25Retriever, "build", record_build), \
             patch.object(DocumentReranker, "rerank", record_rank), \
             patch.object(generate, "_offline_answer", record_context):
            raw = observe(snapshot, protocol, "")
    response = raw["response"]
    if len(contexts) != 1 or len(ranked) != 1 or response["body"]["token_usage"]["total_tokens"] != 0:
        raise ValueError("Expected one offline excerpt generation and one rerank")
    if response["trace_id"] != response["body"]["trace_id"] or response["status"] != 200:
        raise ValueError("API response identity mismatch")
    gold = [item for item in indexed if item["clause_id"] == row["required_clause"]]
    run_id = label + "-" + response["trace_id"]
    case = {"case_id": row["id"], "query": row["query"], "trace_id": response["trace_id"],
            "gold_chunks": gold, "indexed_chunks": indexed, "reranked_chunks": ranked[0],
            "generation_context": {"run_id": run_id, "case_id": row["id"], "query": row["query"],
                                   "trace_id": response["trace_id"], "boundary": "offline_answer_input",
                                   "chunks": contexts[0]},
            "gold_doc_ids": list(dict.fromkeys(c["doc_id"] for c in gold)),
            "pre_rerank": [], "post_rerank": list(dict.fromkeys(c["doc_id"] for c in ranked[0])),
            "pre_rerank_chunks": []}
    by_clause = {item["clause_id"]: item for item in indexed}
    for clause in raw["trace"]["reranking"][0]["input"]:
        item = by_clause[clause]
        case["pre_rerank_chunks"].append({"chunk_id": item["chunk_id"], "doc_id": item["doc_id"]})
    case["pre_rerank"] = list(dict.fromkeys(c["doc_id"] for c in case["pre_rerank_chunks"]))
    if include_rerank:
        case["rerank_observation"] = {
            "run_id": run_id, "case_id": row["id"], "query": row["query"],
            "trace_id": response["trace_id"], "boundary": "reranker_call",
            "call_id": response["trace_id"] + ":rerank:0",
            **rank_calls[0], "output_chunks": ranked[0]}
    runtime = {"python": platform.python_version(), "packages": {name: version(name) for name in
               ("fastapi", "pydantic", "httpx", "langgraph", "jieba", "rank-bm25")}}
    run = {"run_id": run_id, "origin": "observed_offline_api",
           "dataset_sha256": digest({"case_id": row["id"], "query": row["query"], "gold": gold}),
           "corpus_sha256": digest(inputs["policy_files"]),
           "pipeline": {"code": revision, "index": inputs["policy_files"], "model": "offline_extract",
                        "config": {"threshold_route": False, "lock": inputs["dependency_lock_sha256"],
                                   "runtime_sha256": digest(runtime),
                                   "executor_sha256": hashlib.sha256((ROOT / "tools/travel_hotel_case.py").read_text(encoding="utf-8").encode()).hexdigest()}},
           "cases": [case]}
    return {"run": run, "raw_observation": raw, "source_commit": revision, "runtime": runtime,
            "collector_sha256": hashlib.sha256(Path(__file__).read_text(encoding="utf-8").encode()).hexdigest(),
            "observer_sha256": hashlib.sha256((ROOT / "tools/investigate_h022.py").read_text(encoding="utf-8").encode()).hexdigest()}


def make_bundle(left, right, *, protocol_version="1.1"):
    records = [evidence("generation_context", {"baseline_digest": digest(left), "candidate_digest": digest(right)})]
    if protocol_version == "1.2":
        records.append(evidence("rerank_boundary", {"baseline_digest": digest(left), "candidate_digest": digest(right)}))
    return {"protocol_version": protocol_version, "metric": METRIC,
            "adapter": {"name": "clauseguard-offline-generation", "version": "1"},
            "baseline": left, "candidate": right, "allowed_changes": ["code"],
            "provenance": {"producer": "read-only local API instrumentation",
                           "scope": "known n03 development case; no source authentication claim"},
            "evidence": records}


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--worker", choices=VERSIONS)
    args = parser.parse_args()
    if args.worker:
        save(args.directory, capture(args.source.resolve(), VERSIONS[args.worker], args.worker))
        return
    if args.directory.exists():
        parser.error("Use a new directory")
    args.directory.mkdir(parents=True)
    observations = {}
    for label in VERSIONS:
        path = args.directory.resolve() / (label + ".json")
        subprocess.run([sys.executable, "-X", "utf8", "-B", str(Path(__file__).resolve()),
                        "--source", str(args.source.resolve()), "--directory", str(path), "--worker", label],
                       check=True, timeout=90)
        observations[label] = json.loads(path.read_text(encoding="utf-8"))
    traces = [o["raw_observation"]["response"]["trace_id"] for o in observations.values()]
    if len(set(traces)) != 3:
        raise ValueError("Expected three independent requests")
    for name, before, after in (("regression", "baseline", "regressed"), ("repair", "regressed", "repaired")):
        document = make_bundle(observations[before]["run"], observations[after]["run"])
        report = diagnose(document)
        save(args.directory / (name + "-bundle.json"), document)
        save(args.directory / (name + "-report.json"), report)
        (args.directory / (name + ".md")).write_text(markdown(report), encoding="utf-8")
        print(json.dumps(report["claims"], ensure_ascii=False))


if __name__ == "__main__":
    main()
