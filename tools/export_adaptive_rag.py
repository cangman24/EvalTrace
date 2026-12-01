"""Export the r001 example or a complete run using Adaptive-RAG."""
import argparse
import asyncio
import hashlib
import json
import re
import sys
from pathlib import Path

REVISION = "2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8"


BUSINESS_ID = re.compile(
    r"(?<![A-Za-z0-9_])(?=[A-Za-z0-9_]*[A-Za-z])(?=[A-Za-z0-9_]*[0-9])[A-Za-z0-9_]+(?![A-Za-z0-9_])"
)
THRESHOLD_INTENT = re.compile(r"满\s*(?:多少|几(?:块|元)?)|使用门槛|起用金额")


def business_ids(text):
    return {match.group().upper() for match in BUSINESS_ID.finditer(text)}


def threshold_section(query, chunks):
    identifiers = business_ids(query)
    if len(identifiers) != 1 or not THRESHOLD_INTENT.search(query):
        return None
    matches = [chunk for chunk in chunks if identifiers <= business_ids(chunk.section or "")]
    return matches[0] if len(matches) == 1 else None


def describe_chunk(chunk):
    return {"chunk_id": chunk.chunk_id, "section": chunk.section, "text": chunk.content}


async def capture(source, *, batch=False, case_id="r001", reference=None,
                  reranker_mode="lexical", comparison_mode="passthrough",
                  threshold_route=None, inspect_case_id=None):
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
        rows = [row for row in rows if row["id"] == case_id]
        if len(rows) != 1:
            raise ValueError(f"Expected one dataset case with ID {case_id}")

    knowledge = source / "knowledge"
    embedder = HashEmbeddingProvider()
    settings = Settings(_env_file=None, testing=True)
    bm25, store, indexed_chunks = await ingest_to_memory(str(knowledge), embedder, settings)
    retriever = HybridRetriever(bm25, VectorRetriever(store, embedder), rrf_k=60)
    if reranker_mode not in {"lexical", "lexical-ascending"}:
        raise ValueError("Unsupported lexical sorting mode")
    class AscendingProvider(LexicalRerankProvider):
        async def rerank(self, query, documents, *, top_n):
            ranked = await super().rerank(query, documents, top_n=len(documents))
            return sorted(ranked, key=lambda item: item[1])[:top_n]
    provider = LexicalRerankProvider() if reranker_mode == "lexical" else AscendingProvider()
    reranker = DocumentReranker(provider)
    pipeline = {
        "source_commit": REVISION,
        "retrieval": "bm25+hash+rrf",
        "reranker": reranker_mode,
        "candidate_limit": 8,
        "output_limit": 5,
    }

    if threshold_route is not None:
        pipeline["threshold_route"] = "unique-heading-v1" if threshold_route else "disabled"

    if batch or reference is not None:
        corpus_files = {
            path.relative_to(knowledge).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in list_knowledge_files(knowledge)
        }
        metadata = {
            "origin": "observed",
            "dataset_sha256": hashlib.sha256(dataset_bytes).hexdigest(),
            "corpus_sha256": hashlib.sha256(json.dumps(corpus_files, sort_keys=True).encode()).hexdigest(),
            "pipeline": pipeline,
        }

    cases = []
    for row in rows:
        candidates = await retriever.retrieve(row["query"], top_k=pipeline["candidate_limit"])
        promoted = threshold_section(row["query"], indexed_chunks) if threshold_route else None
        if promoted is not None:
            candidates = [promoted, *(chunk for chunk in candidates if chunk.chunk_id != promoted.chunk_id)]
            candidates = candidates[:pipeline["candidate_limit"]]
        reranked = await reranker.rerank(row["query"], candidates, top_n=pipeline["output_limit"])
        if promoted is not None:
            reranked = [promoted, *(chunk for chunk in reranked if chunk.chunk_id != promoted.chunk_id)]
            reranked = reranked[:pipeline["output_limit"]]
        case = {
            "case_id": row["id"],
            "query": row["query"],
            "gold_doc_ids": row["relevant_doc_ids"],
            "pre_rerank": document_ids(candidates),
            "post_rerank": document_ids(reranked),
        }
        if batch or reference is not None:
            case["pre_rerank_chunks"] = [
                {"chunk_id": chunk.chunk_id, "doc_id": chunk.document_id.rsplit("_", 1)[0]}
                for chunk in candidates
            ]
        if row["id"] == inspect_case_id:
            case["chunk_trace"] = {
                "indexed_gold": [describe_chunk(chunk) for chunk in indexed_chunks
                                 if chunk.document_id.rsplit("_", 1)[0] in row["relevant_doc_ids"]],
                "pre_rerank": [describe_chunk(chunk) for chunk in candidates],
                "post_rerank": [describe_chunk(chunk) for chunk in reranked],
                "promoted_chunk_id": promoted.chunk_id if promoted else None,
            }
        if reference is not None:
            verify_reference(reference, metadata, case)
            # The control bypasses reranking and returns the first N input chunks.
            passthrough = document_ids(candidates[:pipeline["output_limit"]])
            if comparison_mode == "lexical-ascending":
                control = DocumentReranker(AscendingProvider())
                passthrough = document_ids(await control.rerank(
                    row["query"], candidates, top_n=pipeline["output_limit"]))
            elif comparison_mode != "passthrough":
                raise ValueError("Unsupported rerun comparison")
            gold = set(case["gold_doc_ids"])
            return {
                **metadata,
                **case,
                "reference_run_id": reference.get("run_id"),
                "experiment": {
                    "variable": "reranker",
                    "baseline": "lexical",
                    "candidate": comparison_mode,
                },
                "rankings": {
                    "lexical": ranking_result(gold, case["post_rerank"]),
                    comparison_mode: ranking_result(gold, passthrough),
                },
            }
        cases.append(case)

    if not batch:
        return {**cases[0], "pipeline": pipeline, "origin": "observed"}

    return {**metadata, "cases": cases}


def verify_reference(reference, metadata, case):
    if not isinstance(reference, dict) or reference.get("origin") != "observed":
        raise ValueError("Targeted rerun requires an observed reference run")
    for name in ("dataset_sha256", "corpus_sha256", "pipeline"):
        if reference.get(name) != metadata[name]:
            raise ValueError(f"Reference mismatch in {name}; export a fresh observed run")
    if not isinstance(reference.get("cases"), list):
        raise ValueError("Reference run must contain a cases list")
    records = [
        row for row in reference["cases"]
        if isinstance(row, dict) and row.get("case_id") == case["case_id"]
    ]
    if len(records) != 1:
        raise ValueError(f"Expected one reference case with ID {case['case_id']}")
    for name in ("query", "gold_doc_ids", "pre_rerank", "pre_rerank_chunks", "post_rerank"):
        if records[0].get(name) != case[name]:
            raise ValueError(f"Reference case mismatch in {name}; fixed-input rerun cannot be verified")


def ranking_result(gold, documents):
    return {
        "post_rerank": documents,
        "hit_at_1": bool(gold.intersection(documents[:1])),
        "gold_ranks": {doc: rank for rank, doc in enumerate(documents, 1) if doc in gold},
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
    destination.add_argument("--rerun-report", type=Path, help="Compare lexical and bypass on one case")
    parser.add_argument("--case-id", help="Case ID for a targeted rerun")
    parser.add_argument("--reference-run", type=Path, help="Observed batch JSON for a targeted rerun")
    parser.add_argument("--run-id", help="Label for the exported batch run")
    args = parser.parse_args()
    if args.batch_output and not args.run_id:
        parser.error("--batch-output requires --run-id")
    if args.run_id and not args.batch_output:
        parser.error("--run-id is only used with --batch-output")

    if args.rerun_report and not (args.case_id and args.reference_run):
        parser.error("--rerun-report requires --case-id and --reference-run")
    if not args.rerun_report and (args.case_id or args.reference_run):
        parser.error("--case-id and --reference-run require --rerun-report")

    if args.rerun_report and args.rerun_report.resolve() == args.reference_run.resolve():
        parser.error("The rerun report must not overwrite the reference run")

    try:
        reference = (
            json.loads(args.reference_run.read_text(encoding="utf-8")) if args.rerun_report else None
        )
        if args.rerun_report and not isinstance(reference, dict):
            raise ValueError("Reference run must be a JSON object")
        baseline = asyncio.run(capture(
            args.source.resolve(), batch=args.batch_output is not None,
            case_id=args.case_id or "r001", reference=reference,
        ))
    except (ValueError, OSError) as error:
        parser.error(str(error))
    if args.rerun_report:
        write_json(args.rerun_report, baseline)
        return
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
