"""Export the r001 example or a complete run using Adaptive-RAG."""
import argparse
import asyncio
import hashlib
import json
import sys
from pathlib import Path

REVISION = "2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8"


async def capture(source, *, batch=False):
    sys.path.insert(0, str(source))
    from app.config.settings import Settings
    from app.providers.embeddings import HashEmbeddingProvider
    from app.providers.reranker import LexicalRerankProvider
    from app.retrieval.hybrid import HybridRetriever
    from app.retrieval.ingest import ingest_to_memory
    from app.retrieval.reranker import DocumentReranker
    from app.retrieval.unstructured_parser import list_knowledge_files
    from app.retrieval.vector import VectorRetriever

    dataset_bytes = (source / "eval/dataset/rag_eval.jsonl").read_bytes()
    rows = [json.loads(line) for line in dataset_bytes.splitlines() if line.strip()]
    if not batch:
        rows = [next(row for row in rows if row["id"] == "r001")]

    knowledge = source / "knowledge"
    embedder = HashEmbeddingProvider()
    settings = Settings(_env_file=None, testing=True)
    bm25, store, _ = await ingest_to_memory(str(knowledge), embedder, settings)
    retriever = HybridRetriever(bm25, VectorRetriever(store, embedder), rrf_k=60)
    reranker = DocumentReranker(LexicalRerankProvider())
    pipeline = {
        "source_commit": REVISION,
        "retrieval": "bm25+hash+rrf",
        "reranker": "lexical",
        "candidate_limit": 8,
        "output_limit": 5,
    }

    cases = []
    for row in rows:
        candidates = await retriever.retrieve(row["query"], top_k=pipeline["candidate_limit"])
        reranked = await reranker.rerank(row["query"], candidates, top_n=pipeline["output_limit"])
        case = {
            "case_id": row["id"],
            "query": row["query"],
            "gold_doc_ids": row["relevant_doc_ids"],
            "pre_rerank": document_ids(candidates),
            "post_rerank": document_ids(reranked),
        }
        if batch:
            case["pre_rerank_chunks"] = [
                {"chunk_id": chunk.chunk_id, "doc_id": chunk.document_id.rsplit("_", 1)[0]}
                for chunk in candidates
            ]
        cases.append(case)

    if not batch:
        return {**cases[0], "pipeline": pipeline, "origin": "observed"}

    corpus_files = {
        path.relative_to(knowledge).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in list_knowledge_files(knowledge)
    }
    return {
        "origin": "observed",
        "dataset_sha256": hashlib.sha256(dataset_bytes).hexdigest(),
        "corpus_sha256": hashlib.sha256(json.dumps(corpus_files, sort_keys=True).encode()).hexdigest(),
        "pipeline": pipeline,
        "cases": cases,
    }


def document_ids(chunks):
    # Match Adaptive-RAG's eval/runner.py document-level deduplication.
    return list(dict.fromkeys(chunk.document_id.rsplit("_", 1)[0] for chunk in chunks))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help=f"Adaptive-RAG checkout at {REVISION}")
    destination = parser.add_mutually_exclusive_group(required=True)
    destination.add_argument("--output-dir", type=Path, help="Export the single r001 example")
    destination.add_argument("--batch-output", type=Path, help="Export the full evaluation run")
    parser.add_argument("--run-id", help="Label for the exported batch run")
    args = parser.parse_args()
    if args.batch_output and not args.run_id:
        parser.error("--batch-output requires --run-id")
    if args.run_id and not args.batch_output:
        parser.error("--run-id is only used with --batch-output")

    baseline = asyncio.run(capture(args.source.resolve(), batch=args.batch_output is not None))
    if args.batch_output:
        write_json(args.batch_output, {"run_id": args.run_id, **baseline})
        return

    gold_ids = set(baseline["gold_doc_ids"])
    if not gold_ids.issubset(baseline["post_rerank"]):
        parser.error("The real trace does not establish the expected baseline hit for r001")
    candidate = {
        **baseline,
        "origin": "fault_injected",
        "injection": "Removed the gold document from recorded candidates and final results",
        "pre_rerank": [doc for doc in baseline["pre_rerank"] if doc not in gold_ids],
        "post_rerank": [doc for doc in baseline["post_rerank"] if doc not in gold_ids],
    }
    for name, trace in (("baseline", baseline), ("candidate", candidate)):
        write_json(args.output_dir / f"{name}.json", trace)


if __name__ == "__main__":
    main()
