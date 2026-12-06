# 详细命令

[项目首页](../README.zh-CN.md) | [English](usage.md)

本页命令从仓库根目录执行，各节说明对应案例、依赖和实验范围。当前交付范围见 [v0.1.0 说明](releases/v0.1.0.md)。

核验 r023 离线业务门禁，运行 `python tools/verify_business_gate.py --directory .local/business-gate-demo`。使用保存的接口响应和标明来源的反例，无需模型密钥。结果包含 11 条评分用例、12 条命令行状态检查和 2 个故意放宽的评分器。[契约与证据边界](r023-service.zh-CN.md#r023-离线门禁加固)

[English](../README.md) | **简体中文**

[r023 业务问题修复与五分钟演示](r023.zh-CN.md)展示答案片段从候选缺失到首位的证据。

[M3 真实模型对照、15次恢复与元回归](m3.zh-CN.md)记录冻结案例、首轮接口失败、修复复验及预算。

[M2 跨管线协议与工具调查](m2.zh-CN.md) 提供统一 investigate 命令、SQLite FTS5 适配及内容寻址证据。

[M1 完整持久调查与真实 CI 失败闭环](m1.zh-CN.md) 已完成。受控排序变更触发失败、自动取证复跑，修复后复验通过。

EvalTrace 帮助开发者定位 RAG 评测回退发生在哪个阶段。它对比两份检索轨迹，并在报告里列出支持判断的证据。

## 五分钟体验：无需模型密钥

Python 3.11+，无需安装依赖，在仓库根目录运行：

```powershell
python tools/demo_diagnosis.py --directory .local/demo/diagnosis-1
```

打开生成的 `diagnosis.md`，搜索 `r015` 查看「已退化，但阶段未定」的证据；`control.md` 展示同输入无退化对照。每次运行使用新目录。

[演示走读与恢复实验](demo.zh-CN.md) · [GitHub 自动化验收](../.github/workflows/offline-acceptance.yml)

演示使用已保存的本地基线与故障注入样本，不调用模型 API。当前提供命令行和 Markdown 报告，尚无 Web 界面。自动化验收在推送后运行，实际状态请查看仓库 Actions。


[整体流程图与 r002 五分钟走读](r002-walkthrough.zh-CN.md)：按实际运行证据讲解输入、归因、复跑与恢复。

## 一条命令完成 r002 调查

准备 README 中指定版本的 Adaptive-RAG 源码，并安装第四轮依赖：

```powershell
python -m pip install -r requirements-round4.txt
python tools/investigate_case.py --source .local/Adaptive-rag-2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8 --directory .local/investigation/r002-1
```

入口核对输入可比性与精排证据，保存输入快照和身份，再通过已有 DBOS / ActionLens 工作流取得本地受理回执，调用只读执行器，最后关联原始退化与真实对照实验。默认输入来自四样本开发集：基线为本地实测，对照为故障注入。当前仅支持 r002 的固定输入精排退化调查，编排不调用模型。

查看输出目录的 `report.md` 与 `investigation.json`。本地实测为一条任务、一次评测；lexical 与 passthrough 均命中首位，结论为「本次策略变更未复现退化」，不推断原始故障根因。

原命令再次运行会复用任务与执行结果；同目录换输入或源码时拒绝复用。失败后保留目录，再运行同一命令继续；FAILED 执行记录仍需核对，不能保证所有错误都自动恢复。复跑真实检索无需启动 Adaptive-RAG Web 服务。

验证「评测已保存、最终报告尚未写出」的故障窗口：

```powershell
python tools/verify_investigation.py --source .local/Adaptive-rag-2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8 --directory .local/investigation/r002-resume-1
```

该实验注入报告写入异常，不是杀进程。恢复和再次运行后，预期仍为一条任务、一次评测，报告完全一致；证据保存在 `resume-verification.json`。杀进程恢复实验见后文。

## 运行 r001 示例

在仓库根目录用 Python 3.11 或更高版本执行以下命令。对比功能只使用 Python 标准库。

```powershell
python -m evaltrace compare --baseline examples/r001/baseline.json --candidate examples/r001/candidate.json
```

示例问题是「定制商品能不能七天无理由退货」，金标文档是 `return_policy`。

| 轨迹 | 精排前 | 精排后 |
| --- | --- | --- |
| 本地实测基线 | 金标文档排第 2 | 金标文档排第 1 |
| 故障注入副本 | 金标文档缺失 | 金标文档缺失 |

[已保存的报告](../examples/r001/report.json) 包含 `verdict: regression_observed`、`stage: retrieval` 以及两次运行的候选列表。证据表明金标文档在精排前就已丢失。要确定具体根因，还需要进一步调查。

想做无退化对照时，把两个输入都设为 `examples/r001/baseline.json`。此时结论为 `no_retrieval_loss_established`。判断逻辑见 [compare()](../evaltrace/__main__.py)。

## 重新生成示例轨迹

基线使用 [Adaptive-RAG 的 2a12a62 版本](https://github.com/JEen-wang/Adaptive-rag/tree/2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8) 的检索组件和评测用例。该仓库采用 [MIT 许可证](https://github.com/JEen-wang/Adaptive-rag/blob/2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8/LICENSE)。导出器在本地运行 BM25、hash 向量检索、RRF 融合和词面精排，再生成标注为故障注入的副本。

要重新生成示例，先将该版本的检出目录或解压后的源码放到下方路径。

```powershell
python -m pip install -r requirements-round1.txt
python tools/export_adaptive_rag.py --source .local/Adaptive-rag-2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8 --output-dir examples/r001
```

开发进度和验收条件见 [TASKS.md](../TASKS.md)。

## 批量比较评测结果

使用上述固定版本的 Adaptive-RAG 源码导出两次运行，然后在仓库根目录执行对比。

```powershell
$source = '.local/Adaptive-rag-2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8'
python tools/export_adaptive_rag.py --source $source --batch-output .local/round2/baseline.json --run-id baseline
python tools/export_adaptive_rag.py --source $source --batch-output .local/round2/candidate.json --run-id candidate
python -m evaltrace compare-batch --baseline .local/round2/baseline.json --candidate .local/round2/candidate.json
python -m unittest discover -s tests -v
```

批量报告按样本 ID 对齐，使用文档级 Hit@1。评测集或语料不同时暂停归因。计划内的检索链路变更可以按字段显式放行，例如 `--allow-change reranker`，报告仍会列出配置差异。归因到精排阶段时，要求两次输入的片段顺序、片段 ID 和所属文档完全一致。

本地独立运行两次，每次 65 条样本，Hit@1 结果全部一致。另用一份故障注入副本验证了召回缺失、精排退化和证据不足。具体案例见 [TASKS.md](../TASKS.md)。

## 固定候选复跑一条样本

按上文命令导出一批真实评测轨迹后，在仓库根目录复跑 `r002`。

```powershell
$source = '.local/Adaptive-rag-2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8'
python tools/export_adaptive_rag.py --source $source --case-id r002 --reference-run .local/round2/baseline.json --rerun-report .local/round3/r002.json
```

导出器对照真实参考运行，核验评测集、语料、检索配置、有序候选片段和词面精排结果。两种排序共用候选片段和输出上限。对 `r002`，两种模式都把 `shipping` 放在首位。词面精排把 `coupons` 排在第 3，跳过精排时排第 5。

## 通过 Agent 取证和复跑

安装第三轮依赖后，使用同一份真实批次运行两个工具。

```powershell
python -m pip install -r requirements-round3.txt
$source = '.local/Adaptive-rag-2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8'
python tools/investigate_rerun.py --source $source --case-id r002 --reference-run .local/round2/baseline.json --report .local/round3/r002-agent.json
```

Pydantic AI 先调用 `inspect_reference`，再调用 `rerun_fixed_candidates`。工具真实执行固定候选复跑，输出校验器依据报告检查 Hit@1 结论。这条命令使用确定性的离线模型驱动来验证集成，调用线上模型 0 次。

## 对比三种诊断策略

安装第三轮依赖后，运行随仓库提供的四样本对照。

```powershell
python tools/benchmark_diagnosis.py --baseline examples/diagnosis-smoke/baseline.json --candidate examples/diagnosis-smoke/candidate.json --labels examples/diagnosis-smoke-labels.json --report .local/round3/diagnosis-smoke.json
```

样例来自本地真实评测及其标明来源的故障注入副本。报告记录每种策略的预测、工具调用和模型请求次数。离线驱动复用基线规则，因此分数仅用于验收集成和计分。配置模型提供方及其依赖后，可通过 `--model` 指定 Pydantic AI 的模型 ID，报告将记录模型返回的 Token 用量。

如果本机已经运行 OpenAI 兼容服务，在评测命令末尾加上 `--model <服务中的模型ID> --base-url http://127.0.0.1:8080/v1`，并使用单独的报告路径。服务须支持聊天补全和工具调用。本地模式使用温度 0、单次输出上限 256 Token，报告逐样本记录失败。

模型辅助策略先检查证据完整性和 Hit@1 是否实际下降。证据缺失时返回 `insufficient_evidence`；Hit@1 不变或改善时返回 `no_regression`。两类情况都记录跳过原因，模型请求和 Token 为零。Hit@1 不变时，排在后面的相关文档仍可能发生名次变化。总分包含这些确定性判断，可从逐样本记录查看哪些结论经过了模型。

## 扩展开发案例

[diagnosis15 案例集](../examples/diagnosis15/manifest.json) 从真实的 65 条评测轨迹选出 15 条，排除了 r001–r004。五种场景各 3 条，标签来自记录在清单中的故障注入操作，指标范围为文档级 Hit@1。这些案例用于开发验收。

```powershell
python tools/benchmark_diagnosis.py --baseline examples/diagnosis15/baseline.json --candidate examples/diagnosis15/candidate.json --labels examples/diagnosis15/labels.json --report .local/round3/diagnosis15-smoke.json
```

报告按诊断类型计分，并区分调用前直接判定与进入模型策略的案例。6 条由调用前检查处理，9 条进入模型策略。离线驱动复用规则逻辑，因此 15/15 用于验收集成。同时改变精排输入和最终排名的案例，期望标签为 `unresolved`，即阶段未定。

## 核验模型的阶段判断

两种模型策略提交最终判断时，都先对照轨迹校验。归因到召回要求金标在候选输入中全部缺失，归因到精排要求有序候选片段一致。越界判断记入 `rejected_conclusions`，触发一次纠正机会。持续越界时，该案例以空预测和错误状态结束。

原单次诊断策略现在可以通过第二次请求纠正非法答案。因此报告衡量的是带证据校验的模型辅助诊断，被拒绝的原判断也会保留。TASKS.md 中此前的原始模型结果供对照。

## 阅读诊断报告

生成中文 Markdown 报告，终端同时保留 JSON 输出。

```powershell
python -m evaltrace compare-batch --baseline examples/diagnosis15/baseline.json --candidate examples/diagnosis15/candidate.json --markdown .local/round3/diagnosis15-report.md
```

在 VS Code 打开文件并使用 Markdown 预览，也可以直接看[随仓库提交的报告](../examples/diagnosis15/report.md)。报告包含运行来源、可比性、样本计数和有序证据。r015 保留阶段未定，并展示两次片段顺序。报告通过本地规则生成，模型调用为零。

## 验证进程中断后的恢复

安装第四轮依赖，每次实验使用一个新目录。

```powershell
python -m pip install -r requirements-round4.txt
python tools/verify_recovery.py --directory .local/round4/my-first-recovery
```

验收脚本启动自己的 DBOS Worker，在诊断步骤中途终止该子进程，再使用同一份 SQLite 数据库和工作流 ID 重启。完成后再启动一次，确认已完成步骤不会重复执行。预期读取完成 1 次、诊断开始 2 次、诊断完成 1 次，恢复后的 JSON 与直接对比一致。日志、数据库、报告和 verification.json 保存在实验目录。本实验验证只读步骤恢复，模型调用为零。

## 恢复丢失的提交回执

```powershell
python -m pip install -r requirements-round4.txt
python tools/verify_submission_recovery.py --directory .local/round4/my-first-submission
```

验收脚本在本地 SQLite 执行器已受理任务、提交尚未返回时终止自己的 Worker。DBOS 恢复工作流，ActionLens 在实验租约过期后返回 UNCERTAIN，独立的只读核对步骤按业务键找回受理记录。提交函数执行一次，执行器保存一条任务。第三次启动读取已完成的工作流，不再创建任务。本实验仅验证本地执行器的任务受理；实际执行见下一节。半秒租约仅用于实验。

## 执行已受理的评测任务

```powershell
python tools/verify_full_rerun.py --source .local/Adaptive-rag-2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8 --directory .local/round4/my-full-rerun
```

这条命令先完成提交回执恢复，再两次调用本地执行器。执行器核对回执，持久化 RUNNING 和 SUCCEEDED 状态，固定候选执行 r002，第二次调用复用已保存的结果。新实验目录里生成 result.json、report.md 和 full-verification.json。实测创建一条任务，执行一次评测，两种排序策略首位均为金标。本实验中断的是提交阶段；执行期间的中断恢复见下一节，旧 REVIEW 记录和失败记录仍需核对。

## 中断评测执行与结果消费

```powershell
python tools/verify_execution_recovery.py --source .local/Adaptive-rag-2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8 --directory .local/round4/my-execution-recovery
```

实验从一条已确认的本地受理记录开始，在检索完成但结果尚未提交时终止执行器，再恢复这项只读评测。随后在 DBOS 消费者读到完成结果后终止进程，验证工作流恢复。实测评测尝试 2 次、完成 1 次、消费结果 2 次，消费者最终结果与执行器记录一致。

操作系统管理的本机锁防止活跃执行器被重复认领。只有已标记 READ_ONLY 且输入身份一致的 RUNNING 记录可以恢复。旧记录默认 REVIEW，失败记录仍需核对。本机制用于本地只读检索，恢复时可能重新执行评测。
