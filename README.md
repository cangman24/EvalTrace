# EvalTrace

**English** | [简体中文](README.zh-CN.md)

Regression checks and evidence replay for RAG application developers. Compare retrieval traces or business answers across an application change, inspect the supporting evidence, and record controlled rerun results.

## Quick start

Use Python 3.12 and run from the repository root. This demo uses only the standard library, archived API responses and labeled negative controls.

```powershell
python -m evaltrace --version
python tools/verify_business_gate.py --directory .local/business-gate-demo
```

Expect 11 answer-and-citation cases, 12 gate outcome checks and two rejected scorer mutations. Use a fresh output directory for each run. Read `summary.json` for all checks, `contradictory_answer-result.json` for a rejected contradictory answer, and `unknown_source-result.json` for an incomplete result when caller references are missing.

This command replays archived material. Rerunning the actual ClauseGuard endpoint requires the pinned source and application dependencies described in the [detailed commands](docs/usage.md).

## Verified capabilities

| Capability | Evidence |
| --- | --- |
| Check chunk boundaries across reranking and offline generation, abstaining when observations are absent | [Protocol 1.1 context](docs/generation-context.zh-CN.md) and [1.2 reranker calls](docs/rerank-boundary.zh-CN.md) |
| Locate a current travel-answer omission in retrieval candidates, replay a hypothesis and preserve a routine repair test | [h022 evidence and repair](docs/h022.zh-CN.md); [new probes expose a neighboring-policy regression](docs/h022-probe.zh-CN.md) |
| Check current ClauseGuard travel answers on ordinary PRs and independently replay failures | [t006 integration, regression and repair evidence](docs/travel-pr.zh-CN.md) |
| Check complete r023 offline answers, specific citations and run identity | [Negative controls](examples/r023/gate-acceptance.json) and [six actual API requests](examples/r023/gate-service-v2.json) |
| Align retrieval runs, check comparability and ordered candidates, retain an unresolved stage | [Case report](examples/diagnosis15/report.md) and [evidence protocol](docs/m2.zh-CN.md) |
| Recover durable investigations after lost receipts, interrupted computation and repeated result reads | [Fifteen trials](examples/m3/results/recovery15.json), with 15 jobs, 20 computation attempts and 15 successful results |
| Turn an observed wrong answer into a repair and routine regression test | [r045 shipping-policy investigation](docs/r045.zh-CN.md) |

The interface consists of command-line tools and JSON/Markdown reports. The [release scope](docs/releases/v0.1.0.md) describes which checks and executors are supported. The r023 automatic investigation was verified on an acceptance PR. See the [service evidence](docs/r023-service.zh-CN.md).

## Interpreting results

The r023 contract covers offline extracts from a fixed policy. Digests check content and evidence linkage, while the caller supplies trusted expected references. Recovery trials cover local read-only evaluation and shared persistent storage, where computation may be repeated.

The historical 36-case controlled development experiment tested commit `87194eb`. Exact matches were 36/36 for rules, 32/36 for a single prompt and 28/36 for tool-assisted investigation. Independent model gains and human investigation savings for the current version remain unmeasured. [Experiment details and failures](docs/m3.zh-CN.md)

## Further use

- [Pinned version and release scope](docs/releases/v0.1.0.md)
- [Batch comparison, targeted reruns and recovery commands](docs/usage.md)
- [r023 business contract and endpoint checks](docs/r023-service.zh-CN.md)
- [Development history](TASKS.md)

Install `requirements-round4.txt` to run the complete unit suite. The [Offline acceptance workflow](.github/workflows/offline-acceptance.yml) also checks out pinned public source and verifies offline diagnosis and process recovery. Hosted results are available in [Actions](https://github.com/cangman24/EvalTrace/actions/workflows/offline-acceptance.yml).
