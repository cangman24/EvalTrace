"""Produce observed r002 traces from independent SQLite FTS5 and Adaptive-RAG pipelines."""
import argparse
import asyncio
import inspect
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from evaltrace.protocol import bundle, digest
from export_adaptive_rag import capture
from complete_local_rerun import source_fingerprint

DOCUMENTS = {
    "shipping": "shipping free shipping remote regions shipping policy",
    "coupons": "coupon discounts shipping coupon payment",
    "pickup": "shipping collection local pickup",
    "payment": "coupon invoice payment",
}
QUERY = "shipping remote coupon"


def descending(scores):
    return sorted(scores, key=lambda row: row[1], reverse=True)


def ascending(scores):
    return sorted(scores, key=lambda row: row[1])


def sqlite_run(settings, run_id):
    with sqlite3.connect(":memory:") as db:
        db.execute("CREATE VIRTUAL TABLE documents USING fts5(doc_id UNINDEXED, text)")
        for doc_id in settings["index"]:
            db.execute("INSERT INTO documents VALUES (?, ?)", (doc_id, DOCUMENTS[doc_id]))
        matches = db.execute(
            "SELECT doc_id, text FROM documents WHERE documents MATCH ? ORDER BY bm25(documents), doc_id",
            ("shipping OR remote OR coupon",)).fetchall()
    candidates = [{"chunk_id": doc_id + "-0", "doc_id": doc_id} for doc_id, _ in matches]
    scored = []
    for doc_id, text in matches:
        score = sum(weight * text.split().count(token) for token, weight in settings["model"].items())
        scored.append((doc_id, score))
    function = ascending if settings["code"] == digest(inspect.getsource(ascending)) else descending
    ranked = function(scored)
    if settings["config"] == "ascending":
        ranked = sorted(scored, key=lambda row: row[1])
    case = {"case_id": "r002", "query": QUERY, "gold_doc_ids": ["shipping"],
            "pre_rerank": [item["doc_id"] for item in candidates], "pre_rerank_chunks": candidates,
            "post_rerank": [doc_id for doc_id, _ in ranked]}
    return {"run_id": run_id, "origin": "observed", "dataset_sha256": digest([QUERY, ["shipping"]]),
            "corpus_sha256": digest(DOCUMENTS), "pipeline": settings, "cases": [case]}


async def produce(source, directory):
    directory.mkdir(parents=True, exist_ok=False)
    before = {"config": "descending", "code": digest(inspect.getsource(descending)),
              "model": {"shipping": 2, "remote": 3, "coupon": 1}, "index": sorted(DOCUMENTS)}
    sqlite_baseline = sqlite_run(before, "sqlite-baseline")
    outputs = {}
    for component in ("config", "code", "model", "index"):
        after = json.loads(json.dumps(before))
        after[component] = {
            "config": "ascending", "code": digest(inspect.getsource(ascending)),
            "model": {"shipping": 0, "remote": 0, "coupon": 10},
            "index": [doc_id for doc_id in before["index"] if doc_id != "shipping"],
        }[component]
        outputs["sqlite-" + component] = bundle(
            {"name": "sqlite-fts5", "version": "1"}, sqlite_baseline,
            sqlite_run(after, "sqlite-" + component), sqlite_run(before, "sqlite-restored"),
            before, after, component,
            {"producer_sha256": digest(Path(__file__).read_text(encoding="utf-8")),
             "query_language": "English", "model_type": "local lexical weighted scorer",
             "controlled_change": True})
    baseline = await capture(source, batch=True)
    candidate = await capture(source, batch=True, reranker_mode="lexical-ascending")
    repaired = await capture(source, batch=True)
    for name, run in (("baseline", baseline), ("candidate", candidate), ("restored", repaired)):
        run["cases"] = [case for case in run["cases"] if case["case_id"] == "r002"]
        run["run_id"] = "adaptive-" + name
        run["pipeline"] = {"config": run["pipeline"]}
    outputs["adaptive-config"] = bundle(
        {"name": "adaptive-rag", "version": "2a12a62"}, baseline, candidate, repaired,
        baseline["pipeline"], candidate["pipeline"], "config",
        {"producer_sha256": digest(Path(__file__).read_text(encoding="utf-8")),
         "source_sha256": source_fingerprint(source), "controlled_change": True})
    for name, document in outputs.items():
        (directory / (name + ".json")).write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return outputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--directory", type=Path, required=True)
    args = parser.parse_args()
    outputs = asyncio.run(produce(args.source.resolve(), args.directory))
    print(json.dumps({"bundles": list(outputs), "api_requests": 0}))


if __name__ == "__main__":
    main()
