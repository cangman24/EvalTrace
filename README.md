# EvalTrace

**English** | [简体中文](README.zh-CN.md)

EvalTrace helps developers see where a RAG evaluation regressed. It compares two retrieval traces and shows the evidence behind a stage-level diagnosis.

## Run the r001 example

From the repository root, run this command with Python 3.11 or later. The comparison uses only the Python standard library.

```powershell
python -m evaltrace compare --baseline examples/r001/baseline.json --candidate examples/r001/candidate.json
```

The case asks whether a custom product is eligible for a seven-day no-reason return. Its expected document is `return_policy`.

| Trace | Before reranking | After reranking |
| --- | --- | --- |
| Observed local baseline | Expected document at rank 2 | Expected document at rank 1 |
| Fault-injected copy | Expected document absent | Expected document absent |

The [saved report](examples/r001/report.json) shows `verdict: regression_observed`, `stage: retrieval` and the candidate lists. The evidence locates the loss before reranking. Identifying the root cause requires further investigation.

For the control, pass `examples/r001/baseline.json` as both inputs. The verdict is `no_retrieval_loss_established`. The rule is in [compare()](evaltrace/__main__.py#L6).

## Rebuild the sample traces

The baseline uses the retrieval components and evaluation case from [Adaptive-RAG at 2a12a62](https://github.com/JEen-wang/Adaptive-rag/tree/2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8), which is [MIT-licensed](https://github.com/JEen-wang/Adaptive-rag/blob/2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8/LICENSE). The exporter runs BM25, hash embeddings, RRF and lexical reranking locally, then generates the labeled fault-injected copy.

Place a checkout or extracted source archive of that revision at the path below to rebuild the samples.

```powershell
python -m pip install -r requirements-round1.txt
python tools/export_adaptive_rag.py --source .local/Adaptive-rag-2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8 --output-dir examples/r001
```

Development progress and acceptance criteria are tracked in [TASKS.md](TASKS.md).
