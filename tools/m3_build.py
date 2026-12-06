"""Build 36 frozen synthetic cases from independent SQLite executions."""
import argparse
import copy
import inspect
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from evaltrace.protocol import bundle, digest, evidence
from m2_adapters import ascending, descending

import sqlite3


def run(settings, documents, query, case_id, run_id):
    with sqlite3.connect(":memory:") as db:
        db.execute("CREATE VIRTUAL TABLE docs USING fts5(id UNINDEXED, body)")
        for doc_id in settings["index"]:
            db.execute("INSERT INTO docs VALUES (?,?)", (doc_id, documents[doc_id]))
        expression = " OR ".join('"' + word + '"' for word in query.lower().split())
        matches = db.execute("SELECT id,body FROM docs WHERE docs MATCH ? ORDER BY bm25(docs),id",
                             (expression,)).fetchall()
    scored = [(doc_id, sum(weight * text.split().count(token)
                           for token, weight in settings["model"].items())) for doc_id, text in matches]
    function = ascending if settings["code"] == digest(inspect.getsource(ascending)) else descending
    ranked = function(scored)
    if settings["config"] == "ascending":
        ranked = ascending(scored)
    chunks = [{"chunk_id": doc_id + "-0", "doc_id": doc_id} for doc_id, _ in matches]
    case = {"case_id": case_id, "query": query, "gold_doc_ids": ["policy"],
            "pre_rerank": [row["doc_id"] for row in chunks], "pre_rerank_chunks": chunks,
            "post_rerank": [row[0] for row in ranked]}
    return {"run_id": run_id, "origin": "observed", "dataset_sha256": digest([query, ["policy"]]),
            "corpus_sha256": digest(documents), "pipeline": settings, "cases": [case]}


def build(directory):
    spec = json.loads((ROOT / "examples/m3/protocol.json").read_text(encoding="utf-8"))
    directory.mkdir(parents=True, exist_ok=False)
    scenarios = [name for name, count in spec["allocation"].items() for _ in range(count)]
    questions = [question for _, group in spec["domains"] for question in group]
    labels = {}
    manifest = []
    for index, (scenario, question) in enumerate(zip(scenarios, questions), 1):
        case_id = f"m3-{index:03d}"
        query = question.lower()
        tokens = query.split()
        documents = {"policy": query + " " + query, "promotion": tokens[0] + " promo promo promo",
                     "support": tokens[1] + " support", "notice": tokens[-1] + " notice"}
        before = {"config": "descending", "code": digest(inspect.getsource(descending)),
                  "model": dict.fromkeys(tokens, 1), "index": sorted(documents)}
        after = copy.deepcopy(before)
        component = scenario if scenario in {"config", "code", "model", "index"} else "config"
        if scenario in {"config", "missing", "mixed"}:
            after["config"] = "ascending"
        if scenario in {"code", "mixed"}:
            after["code"] = digest(inspect.getsource(ascending))
        if scenario == "model":
            after["model"] = {**dict.fromkeys(tokens, 0), "promo": 10}
        if scenario == "index":
            after["index"].remove("policy")
        baseline = run(before, documents, query, case_id, case_id + "-baseline")
        candidate = run(after, documents, query, case_id, case_id + "-candidate")
        repaired = run(before, documents, query, case_id, case_id + "-restored")
        document = bundle({"name": "sqlite-fts5-m3", "version": "1"}, baseline, candidate, repaired,
                          before, after, component, {"controlled_change": True,
                          "producer_sha256": digest(Path(__file__).read_text(encoding="utf-8"))})
        if scenario == "missing":
            document["candidate"]["cases"][0].pop("pre_rerank_chunks")
            document["evidence"] = []
        if scenario == "mixed":
            document["allowed_changes"] = ["config", "code"]
        verdict = "unchanged" if scenario == "unchanged" else (
            "insufficient_evidence" if scenario == "missing" else "regression")
        stage = None if scenario in {"unchanged", "missing"} else ("retrieval" if scenario == "index" else "reranking")
        cause = scenario + "_change" if scenario in {"config", "code", "model", "index"} else None
        labels[case_id] = {"verdict": verdict, "stage": stage, "cause": cause}
        path = directory / (case_id + ".json")
        path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        manifest.append({"case_id": case_id, "scenario": scenario, "query": question,
                         "bundle_digest": digest(document)})
    (directory / "labels.json").write_text(json.dumps(labels, indent=2) + "\n", encoding="utf-8")
    (directory / "manifest.json").write_text(json.dumps({
        "protocol_digest": digest(spec), "cases": manifest, "labels_digest": digest(labels),
        "dataset_type": "synthetic controlled-change acceptance"}, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"case_count": len(labels), "protocol_digest": digest(spec)}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    build(parser.parse_args().directory)


if __name__ == "__main__":
    main()
