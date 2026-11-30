"""Export r001 using the pinned Adaptive-RAG retrieval components."""
import argparse
import asyncio
import json
import sys
from pathlib import Path

REVISION = "2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8"


async def capture(source, case_id):
    sys.path.insert(0, str(source))
    from app.config.settings import Settings
    from app.providers.embeddings import HashEmbeddingProvider
    from app.providers.reranker import LexicalRerankProvider
    from app.retrieval.hybrid import HybridRetriever
    from app.retrieval.ingest import ingest_to_memory
    from app.retrieval.reranker import DocumentReranker
    from app.retrieval.vector import VectorRetriever

    dataset = source / "eval/dataset/rag_eval.jsonl"
    rows = [json.loads(line) for line in dataset.read_text(encoding="utf-8").splitlines() if line.strip()]
    row = next(row for row in rows if row["id"] == case_id)
    embedder = HashEmbeddingProvider()
    settings = Settings(_env_file=None, testing=True)
    bm25, store, _ = await ingest_to_memory(str(source / "knowledge"), embedder, settings)
    retriever = HybridRetriever(bm25, VectorRetriever(store, embedder), rrf_k=60)
    candidates = await retriever.retrieve(row["query"], top_k=8)
    reranked = await DocumentReranker(LexicalRerankProvider()).rerank(row["query"], candidates, top_n=5)

    def document_ids(chunks):
        # Match Adaptive-RAG's eval/runner.py document-level deduplication.
        return list(dict.fromkeys(chunk.document_id.rsplit("_", 1)[0] for chunk in chunks))

    return {
        "case_id": case_id,
        "query": row["query"],
        "gold_doc_ids": row["relevant_doc_ids"],
        "pipeline": {
            "source_commit": REVISION,
            "retrieval": "bm25+hash+rrf",
            "reranker": "lexical",
            "candidate_limit": 8,
            "output_limit": 5,
        },
        "origin": "observed",
        "pre_rerank": document_ids(candidates),
        "post_rerank": document_ids(reranked),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help=f"Adaptive-RAG checkout at {REVISION}")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    baseline = asyncio.run(capture(args.source.resolve(), "r001"))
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
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for name, trace in (("baseline", baseline), ("candidate", candidate)):
        (args.output_dir / f"{name}.json").write_text(
            json.dumps(trace, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )


if __name__ == "__main__":
    main()
