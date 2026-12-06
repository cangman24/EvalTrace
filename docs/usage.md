# Detailed commands

[Project overview](../README.md) | [简体中文](usage.zh-CN.md)

Run these commands from the repository root. Each section describes its own case, dependencies and experiment scope. The release overview is in [v0.1.0](releases/v0.1.0.md).

Verify the r023 offline business gate with `python tools/verify_business_gate.py --directory .local/business-gate-demo`. Saved API responses and labeled negative controls exercise 11 scoring cases, 12 CLI outcomes and two deliberately weakened scorers. No model key is required. [Contract and evidence boundaries](r023-service.zh-CN.md#r023-离线门禁加固)

**English** | [简体中文](../README.zh-CN.md)

[r023 business-case fix and five-minute walkthrough (Chinese)](r023.zh-CN.md) shows how an answer chunk was recovered and ranked first.

[M3 real-model comparison, fifteen recovery trials and meta-regression (Chinese)](m3.zh-CN.md) publishes frozen cases, the initial schema failure, repaired verification and costs.

[M2 cross-pipeline protocol and investigation tools (Chinese)](m2.zh-CN.md) adds the shared investigate CLI, SQLite FTS5 adapter and content-addressed evidence.

[M1 durable investigation and CI failure-to-fix walkthrough (Chinese)](m1.zh-CN.md) includes a real controlled ranking regression, automatic investigation and a successful repaired run.

EvalTrace helps developers see where a RAG evaluation regressed. It compares two retrieval traces and shows the evidence behind a stage-level diagnosis.

## Five-minute demo: no model key

With Python 3.11+, run from the repository root. No dependencies are needed:

```powershell
python tools/demo_diagnosis.py --directory .local/demo/diagnosis-1
```

Open the generated Chinese `diagnosis.md` and find `r015`: Hit@1 regressed, but changed reranking inputs leave the stage unresolved. `control.md` compares identical inputs. Use a fresh output directory each time.

[Demo walkthrough (Chinese)](demo.zh-CN.md) · [GitHub acceptance workflow](../.github/workflows/offline-acceptance.yml)

The demo uses saved local traces and fault-injected development fixtures, with no model API calls. The interface is a CLI with Markdown reports. Acceptance runs after a push; check repository Actions for the actual hosted result.


[Architecture and five-minute r002 walkthrough (Chinese)](r002-walkthrough.zh-CN.md) explains the actual evidence, rerun and recovery flow.

## Investigate r002 with one command

Prepare the pinned Adaptive-RAG source described below and install round-four dependencies:

```powershell
python -m pip install -r requirements-round4.txt
python tools/investigate_case.py --source .local/Adaptive-rag-2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8 --directory .local/investigation/r002-1
```

The entry point checks comparability and fixed-input reranking evidence, saves input identity and snapshots, obtains a local acceptance receipt through the existing DBOS / ActionLens workflow, executes the read-only rerun, and links the evidence in `report.md` and `investigation.json`. Default inputs are an observed baseline and a fault-injected development fixture. This slice supports r002 only and uses deterministic orchestration without model calls.

The observed experiment created one job and ran one evaluation. Both lexical and passthrough retained Hit@1, so the tested change did not reproduce the regression. This does not establish the original failure cause. Repeat the same command to reuse persisted results. Changed inputs or source are rejected in the same directory; FAILED executions still require review. No Adaptive-RAG web server is needed.

Verify recovery after a final-report write failure:

```powershell
python tools/verify_investigation.py --source .local/Adaptive-rag-2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8 --directory .local/investigation/r002-resume-1
```

This injects a report write error after the real evaluation has been persisted. Recovery and completed replay must retain one job, one evaluation and identical reports. Evidence is saved in `resume-verification.json`. This is an exception-injection test; process-kill tests are documented separately below.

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

The [saved report](../examples/r001/report.json) shows `verdict: regression_observed`, `stage: retrieval` and the candidate lists. The evidence locates the loss before reranking. Identifying the root cause requires further investigation.

For the control, pass `examples/r001/baseline.json` as both inputs. The verdict is `no_retrieval_loss_established`. The rule is in [compare()](../evaltrace/__main__.py).

## Rebuild the sample traces

The baseline uses the retrieval components and evaluation case from [Adaptive-RAG at 2a12a62](https://github.com/JEen-wang/Adaptive-rag/tree/2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8), which is [MIT-licensed](https://github.com/JEen-wang/Adaptive-rag/blob/2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8/LICENSE). The exporter runs BM25, hash embeddings, RRF and lexical reranking locally, then generates the labeled fault-injected copy.

Place a checkout or extracted source archive of that revision at the path below to rebuild the samples.

```powershell
python -m pip install -r requirements-round1.txt
python tools/export_adaptive_rag.py --source .local/Adaptive-rag-2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8 --output-dir examples/r001
```

Development progress and acceptance criteria are tracked in [TASKS.md](../TASKS.md).

## Compare a batch of evaluations

Export two runs from the pinned Adaptive-RAG source and compare them from the repository root.

```powershell
$source = '.local/Adaptive-rag-2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8'
python tools/export_adaptive_rag.py --source $source --batch-output .local/round2/baseline.json --run-id baseline
python tools/export_adaptive_rag.py --source $source --batch-output .local/round2/candidate.json --run-id candidate
python -m evaltrace compare-batch --baseline .local/round2/baseline.json --candidate .local/round2/candidate.json
python -m unittest discover -s tests -v
```

The batch report aligns cases by ID and uses document-level Hit@1. Dataset or corpus differences block attribution. To approve a planned pipeline change, pass its exact field name, for example `--allow-change reranker`. The change is still listed in the report. A reranking diagnosis requires the same ordered input chunks, including their document IDs.

The local check compared two independent runs of all 65 cases. All Hit@1 outcomes matched. A separate fault-injected copy exercised retrieval loss, reranking loss, and missing evidence. See [TASKS.md](../TASKS.md) for the observed cases.

## Rerun one case with fixed candidates

After exporting an observed batch with the commands above, rerun `r002` from the repository root:

```powershell
$source = '.local/Adaptive-rag-2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8'
python tools/export_adaptive_rag.py --source $source --case-id r002 --reference-run .local/round2/baseline.json --rerun-report .local/round3/r002.json
```

The exporter checks the dataset, corpus, pipeline, ordered chunks and lexical ranking against the observed reference. It then reports lexical reranking and passthrough using the same retrieved chunks and output limit. For `r002`, both modes put `shipping` first. Lexical reranking places `coupons` third, versus fifth with passthrough.

## Inspect and rerun through the Agent

Install the third-round dependencies, then use the same observed batch to exercise the two tools.

```powershell
python -m pip install -r requirements-round3.txt
$source = '.local/Adaptive-rag-2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8'
python tools/investigate_rerun.py --source $source --case-id r002 --reference-run .local/round2/baseline.json --report .local/round3/r002-agent.json
```

Pydantic AI calls `inspect_reference`, then `rerun_fixed_candidates`. The fixed-input rerun is real, and the final Hit@1 claim is checked against its evidence. This command uses a deterministic offline model driver to verify the integration and makes zero hosted model calls.

## Score diagnosis strategies

After installing the third-round dependencies, run the bundled four-case comparison:

```powershell
python tools/benchmark_diagnosis.py --baseline examples/diagnosis-smoke/baseline.json --candidate examples/diagnosis-smoke/candidate.json --labels examples/diagnosis-smoke-labels.json --report .local/round3/diagnosis-smoke.json
```

The fixtures are a subset of the observed evaluation and its labeled fault-injected counterpart. The report shows each prediction, tool calls and model requests. The offline driver uses the same rule as the baseline, so these scores verify integration and scoring. For a model evaluation, add `--model` with a Pydantic AI model ID after configuring its provider and dependencies. The report then includes reported token usage.

For a running local OpenAI-compatible service, append `--model <served-model-id> --base-url http://127.0.0.1:8080/v1` to the benchmark command. Use a separate report path for the model run. The endpoint must expose chat completions with tool calling. Local settings are temperature 0 and a 256-token completion limit. The report records failures per strategy and case.

The model-assisted strategies first validate the evidence and check whether Hit@1 actually regressed. Incomplete cases return `insufficient_evidence`; unchanged or improved Hit@1 returns `no_regression`. Both paths record the skip reason and zero model requests/tokens. Lower-ranked relevant documents can still move when Hit@1 stays unchanged. Overall scores include these deterministic decisions; use per-case records to distinguish them from model predictions.

## Extended development cases

The [diagnosis15 suite](../examples/diagnosis15/manifest.json) contains 15 cases from the observed 65-query run, excluding r001–r004. Each of five scenarios has three cases. Labels come from recorded injection operations. They are development cases, with document-level Hit@1 as the target metric.

```powershell
python tools/benchmark_diagnosis.py --baseline examples/diagnosis15/baseline.json --candidate examples/diagnosis15/candidate.json --labels examples/diagnosis15/labels.json --report .local/round3/diagnosis15-smoke.json
```

The report includes per-diagnosis counts and separates preflight decisions from cases sent to the model. Six cases are resolved before inference; nine enter the model strategies. The offline driver repeats the rule logic, so its 15/15 result verifies the integration. A changed input plus a changed ranking has the expected label `unresolved`.

## Validate a model's stage claim

Both model strategies now check final stage claims against the trace before accepting them. A retrieval claim requires all gold documents to be absent from the candidate input. A reranking claim requires the same ordered input chunks. Invalid claims are recorded in `rejected_conclusions` and trigger one correction attempt. Repeated violations produce a failed case with an empty prediction.

The single-prompt strategy may now make a second request to correct an invalid answer. Reports therefore measure model-assisted diagnosis with evidence validation, and retain rejected claims for auditing. The earlier raw-model results in TASKS.md remain a reference.

## Read the diagnosis report

Generate a Chinese Markdown report alongside the JSON printed to the terminal:

```powershell
python -m evaltrace compare-batch --baseline examples/diagnosis15/baseline.json --candidate examples/diagnosis15/candidate.json --markdown .local/round3/diagnosis15-report.md
```

Open the file in VS Code with Markdown Preview, or read the [committed example](../examples/diagnosis15/report.md). It includes provenance, comparability, counts, ordered document evidence and chunk comparisons. Case r015 retains an unresolved stage. Report generation makes zero model calls.

## Verify recovery after a process crash

Install the fourth-round dependencies, then use a fresh directory for each experiment:

```powershell
python -m pip install -r requirements-round4.txt
python tools/verify_recovery.py --directory .local/round4/my-first-recovery
```

The verifier starts its own DBOS worker, kills that child process during the diagnosis step, and restarts it with the same SQLite database and workflow ID. It then starts the completed workflow once more. The expected execution counts are one completed read, two diagnosis starts, and one diagnosis completion. The recovered JSON must match a direct comparison. Logs, database, report and verification.json stay in the experiment directory. This experiment makes zero model calls and tests read-only step recovery.

## Recover a lost submission receipt

```powershell
python -m pip install -r requirements-round4.txt
python tools/verify_submission_recovery.py --directory .local/round4/my-first-submission
```

The verifier kills its own worker after a local SQLite executor has accepted a job but before the submission returns. DBOS resumes the workflow, ActionLens reports UNCERTAIN after the experiment lease expires, and a separate read-only reconciliation step finds the existing acceptance record. The business submission runs once and the executor stores one job. A third worker retrieves the successful workflow without creating another job. This is a local executor simulation of submission acceptance. Actual evaluation execution is covered in the next section. The half-second lease is an experiment setting.

## Execute the accepted evaluation job

```powershell
python tools/verify_full_rerun.py --source .local/Adaptive-rag-2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8 --directory .local/round4/my-full-rerun
```

This runs acceptance recovery, then invokes the local executor twice. The executor checks the receipt, persists RUNNING and SUCCEEDED states, executes r002 on fixed candidates, and reuses its stored result on the second invocation. It produces result.json, report.md and full-verification.json in the fresh experiment directory. The observed run created one job and executed one evaluation. Both ranking strategies retained a gold top document. This experiment interrupts submission before evaluation execution. The next section covers execution recovery; legacy REVIEW and failed records still require review.

## Interrupt evaluation and result consumption

```powershell
python tools/verify_execution_recovery.py --source .local/Adaptive-rag-2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8 --directory .local/round4/my-execution-recovery
```

The experiment starts from a confirmed local acceptance, kills the evaluator after retrieval returns but before its result is committed, and reruns the read-only evaluation. It then kills a DBOS consumer after reading the completed executor result and verifies recovery. The observed counts are two evaluation attempts, one completion, and two result reads. The consumer result matches the executor record.

An OS-managed local lock prevents concurrent evaluators from claiming the same experiment. A RUNNING execution is reclaimable only under the stored READ_ONLY policy and matching input identity. Legacy REVIEW records and failed executions remain blocked for review. This recovery applies to local read-only retrieval; the execution may run more than once.
