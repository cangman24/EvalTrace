"""Record the r045 answer and the actual retrieval stages from ClauseGuard's chat API."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from unittest.mock import patch

from eval_clauseguard_holdout import evaluate, snapshot_of

REFERENCE_COMMIT = "09c16eca7a46fc6f41bdd46b3777b32027ad7895"
SECTION = {"title": "shipping_address", "section": "已揽收"}
CASE = {
    "id": "r045",
    "query": "已经有运单号了还能改到外省吗",
    "facts": [
        {
            "label": "已揽收后不能跨省改派",
            "answer_regex": r"(?:不能|不可|不得|无法|不支持|不允许)\s*(?:跨省|改到外省)",
            "citations": [SECTION],
        },
        {
            "label": "可以申请改派到同城地址",
            "answer_regex": r"(?<!不)(?:只能|只可|可以|可)\s*(?:申请[「“]?)?改派[」”]?\s*(?:到|至)?同城",
            "citations": [SECTION],
        },
    ],
}


def describe(chunks):
    return [
        {"chunk_id": chunk.chunk_id, "title": chunk.title, "section": chunk.section}
        for chunk in chunks
    ]


def observe(snapshot, promote_candidate):
    from app.retrieval.bm25 import BM25Retriever
    from app.retrieval.hybrid import HybridRetriever
    from app.retrieval.reranker import DocumentReranker

    build = BM25Retriever.build
    retrieve = HybridRetriever.retrieve
    rerank = DocumentReranker.rerank
    trace = {"indexed_policy": [], "retrieval": [], "reranking": []}

    def record_index(self, corpus):
        build(self, corpus)
        trace["indexed_policy"] = [
            item for item in describe(corpus)
            if (item["title"], item["section"]) == (SECTION["title"], SECTION["section"])
        ]

    async def record_retrieval(self, query, *, top_k):
        result = await retrieve(self, query, top_k=top_k)
        call = {"query": query, "top_k": top_k}
        if promote_candidate:
            first = next((chunk for chunk in result
                          if (chunk.title, chunk.section) == (SECTION["title"], SECTION["section"])), None)
            if first is None:
                raise ValueError("Priority control requires the policy to be in the original candidates")
            call["unmodified_chunks"] = describe(result)
            result = [first, *(chunk for chunk in result if chunk.chunk_id != first.chunk_id)]
        call["chunks"] = describe(result)
        trace["retrieval"].append(call)
        return result

    async def record_reranking(self, query, chunks, *, top_n):
        before = describe(chunks)
        result = await rerank(self, query, chunks, top_n=top_n)
        trace["reranking"].append({
            "query": query, "top_n": top_n, "input": before, "output": describe(result),
        })
        return result

    with (patch.object(BM25Retriever, "build", record_index),
          patch.object(HybridRetriever, "retrieve", record_retrieval),
          patch.object(DocumentReranker, "rerank", record_reranking)):
        response = evaluate(snapshot, [CASE], True, include_trace=True)[CASE["id"]]
    return response, trace


def inspect(source, revision, correct_policy_term, promote_candidate):
    commit = subprocess.check_output(
        ["git", "-C", str(source), "rev-parse", "--verify", "--end-of-options", f"{revision}^{{commit}}"],
        text=True,
    ).strip()
    with snapshot_of(source, commit) as snapshot:
        dataset = (snapshot / "eval/dataset/rag_eval.jsonl").read_text(encoding="utf-8")
        rows = [json.loads(line) for line in dataset.splitlines() if line.strip()]
        dataset_entry, = (row for row in rows if row["id"] == CASE["id"])
        if dataset_entry["query"] != CASE["query"]:
            raise ValueError("The query changed in the selected ClauseGuard snapshot")
        policy_path = snapshot / "knowledge/shipping_address.md"
        if correct_policy_term:
            original = policy_path.read_bytes()
            before, after = "运费单号".encode(), "运单号".encode()
            if original.count(before) != 1:
                raise ValueError("Expected to correct one occurrence of the policy term")
            policy_path.write_bytes(original.replace(before, after))
        policy_bytes = policy_path.read_bytes()
        knowledge = policy_bytes.decode("utf-8")
        section = knowledge.split("\n## 已揽收\n", 1)[1].split("\n## ", 1)[0].strip()
        response, trace = observe(snapshot, promote_candidate)

    variant = "policy_term_correction" if correct_policy_term else "observed"
    if promote_candidate:
        variant = "policy_term_correction_and_candidate_priority_control"

    return {
        "case": CASE,
        "dataset_entry": dataset_entry,
        "clauseguard_commit": commit,
        "endpoint": "POST /api/v1/chat",
        "variant": variant,
        "policy_sha256": hashlib.sha256(policy_bytes).hexdigest(),
        "generation": "offline_extractive",
        "model_api_requests": 0,
        "source_excerpt": {"path": "knowledge/shipping_address.md", **SECTION, "text": section},
        "response": response,
        "trace": trace,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="Local ClauseGuard Git repository")
    parser.add_argument("--revision", default=REFERENCE_COMMIT)
    parser.add_argument("--correct-policy-term", action="store_true",
                        help="Replace 运费单号 with 运单号 solely in the temporary source snapshot")
    parser.add_argument("--promote-candidate", action="store_true",
                        help="Control: move the correct candidate to first without changing ClauseGuard")
    parser.add_argument("--output", type=Path, required=True, help="New JSON report path")
    args = parser.parse_args()
    if args.promote_candidate and not args.correct_policy_term:
        parser.error("--promote-candidate requires --correct-policy-term")
    output = args.output.resolve()
    if output.exists():
        parser.error("Give each inspection a new report path")
    report = inspect(args.source.resolve(), args.revision, args.correct_policy_term, args.promote_candidate)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({"passed": report["response"]["passed"], "report": str(output)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
