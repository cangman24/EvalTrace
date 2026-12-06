# EvalTrace 整体流程与 r002 五分钟走读

本文讲解早期 tools/investigate_case.py 入口。完整持久调查及真实 CI 闭环已在 [M1](m1.zh-CN.md) 交付。

核对日期：2026-12-01。依据当前代码、用户运行目录 `.local/my-investigation` 及已通过的 [GitHub 验收](https://github.com/cangman24/EvalTrace/actions/runs/46600527277)。

本次只整理已有能力，不修改简历。简历原文继续作为后续开发目标；功能可通过开发逐项补齐，效果指标须按实际实验核验，未达到的保留差距。

## 先用一句话理解

开发者调整 RAG 后，可能发现检索指标下降。EvalTrace 对照两份运行轨迹，检查证据是否足以定位损失阶段，再执行一次受控复跑，把输入证据、任务和实验结论关联起来，并保留中断后继续处理的依据。

输入是检索轨迹 JSON，不是直接向系统提一个业务问题。r002 中的问题用于检索实验；当前流程没有生成最终业务回答，也没有验证完整回答正确率。

## 整体流程图

实线是当前统一入口的实际调用；虚线是 CI 对功能的验收。当前不是由被测项目 CI 失败自动触发调查。

```mermaid
flowchart TD
    A["两份轨迹 JSON<br/>真实基线 + 故障注入对照"] --> B["统一入口 investigate_case.py<br/>当前支持 r002"]
    B --> C{"运行可比且有固定输入精排退化？"}
    C -->|"否"| X["停止提交<br/>明确当前入口不支持的情况"]
    C -->|"是"| D["保存输入快照与身份<br/>本机锁保护调查目录"]
    D --> E["DBOS 持久提交工作流<br/>ActionLens 操作账本"]
    E --> F["本地 SQLite 执行器受理任务<br/>回执不确定时按业务键核对"]
    F --> G{"核对回执与执行身份<br/>已有成功结果？"}
    G -->|"首次或允许恢复只读计算"| H["实际检索与固定候选对照<br/>lexical / passthrough"]
    G -->|"是，复用保存的结果"| I
    H --> I["保存执行结果与调查结论<br/>JSON + Markdown"]
    J["GitHub Actions<br/>单测与故障恢复验收"] -.-> B
```

首次成功执行的主线是读取输入、受理任务、实际复跑、保存报告。原命令再次运行时，提交工作流取得已完成回执，执行器读取 SUCCEEDED 结果，随后重新生成同样的调查报告，不再次计算检索。

当前整个调查由 CLI 串联。DBOS 持久化的是提交工作流；评测执行状态由本地执行器 SQLite 保存。两者配合完成恢复，不应将整条调查描述成一个已实现的 DBOS 工作流。

## 各部分具体干什么

| 部分 | 当前职责 | 从哪里读 |
| --- | --- | --- |
| 统一入口 | 校验、快照、调用提交与复跑、汇总报告 | [investigate_case.investigate](../tools/investigate_case.py#L95) |
| 比较器 | 检查两次运行能否比较，按样本判断 Hit@1 变化及阶段证据 | [compare_runs / compare_case](../evaltrace/batch.py) |
| DBOS | 持久化提交步骤与结果，支持失联步骤恢复 | [submit_workflow](../tools/submission_worker.py#L100) |
| ActionLens | 维护提交操作账本；遇到 UNCERTAIN 时按执行器记录独立核对 | [submit_step / reconcile_step](../tools/submission_worker.py) |
| 本地执行器 | 核对受理回执、互斥执行、保存 RUNNING / SUCCEEDED / FAILED，复用结果 | [run_job](../tools/complete_local_rerun.py#L30) |
| Adaptive-RAG 导出器 | 运行 BM25 + hash 向量 + RRF + 词面精排，固定候选做对照 | [capture](../tools/export_adaptive_rag.py#L12) |
| Pydantic AI | 独立的工具调查集成与规则 / 单次模型 / 多步模型实验；尚未接入本图统一入口 | [investigate_rerun](../tools/investigate_rerun.py)、[benchmark_diagnosis](../tools/benchmark_diagnosis.py) |
| GitHub Actions | 在独立环境运行验收并上传证据 | [offline-acceptance.yml](../.github/workflows/offline-acceptance.yml) |

本地执行器是 SQLite 模拟任务受理加真实本地检索执行；不是已经接入远程任务服务。稳定操作键目前为 r002-rerun-001，账本隔离在实验目录内，不能据此宣称跨目录或多机全局去重。

## 演示前准备

在 VS Code 打开仓库根目录，使用已安装第四轮依赖的虚拟环境，并准备固定版本 Adaptive-RAG 源码。无需启动它的 FastAPI 服务，也无需模型密钥。

```powershell
Set-Location E:\lfs\agentaidev\EvalTrace
.\.venv\Scripts\python.exe tools/investigate_case.py --source .local/Adaptive-rag-2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8 --directory .local/my-investigation
```

上面的目录已有你的运行记录，因此现在执行是在演示结果复用。要观察首次计算，用新的目录，如 `.local/my-investigation-demo-1`，后面的文件读取也对应换目录。每次演示前确认源码及输入没有改动，否则输入身份检查会阻止复用。

提前打开：
- `.local/my-investigation/report.md`：用 VS Code Markdown 预览。
- `.local/my-investigation/investigation.json`：完整证据。
- `.local/my-investigation/job/events.jsonl`：执行事件。
- [已成功的 GitHub Actions 运行](https://github.com/cangman24/EvalTrace/actions/runs/46600527277)。

## 0:00–0:40：讲清问题和输入

讲解词：

> 这是一个帮助开发者调查 RAG 检索退化的工具。r002 的问题是“满59包邮吗偏远地区呢”，标注的相关文档是 shipping 和 coupons。我输入两份运行轨迹：基线来自真实本地检索，对照通过故障注入改变最终排名。先定位损失阶段，再做实际复跑。

这里的金标是评测集提供的相关文档标签。文档级 Hit@1 表示最终第一篇文档属于金标集合；并不要求两篇金标都在第一名，也不代表已经生成完整正确的回答。

## 0:40–1:40：解释为什么指向精排

在 `investigation.json` 查看 `finding`：

```json
{
  "case_id": "r002",
  "verdict": "regression",
  "stage": "reranking",
  "baseline_hit_at_1": true,
  "candidate_hit_at_1": false
}
```

这是文件中的字段摘录，完整对象还包含金标与有序证据。

| 检查项 | 基线 | 故障注入对照 |
| --- | --- | --- |
| 进入精排的有序候选片段 | 8 个 | 与基线完全一致 |
| 最终首位文档 | shipping | shipping_cod |
| Hit@1 | true | false |

讲解词：

> 两次运行的数据、语料和管线配置可比；精排前的片段 ID、所属文档及顺序相同，金标也还在候选中。变化出现在精排输出，因此证据支持精排阶段退化。这里定位的是损失阶段，还没有证明具体实现故障。

片段与文档是两种粒度：8 个片段可能来自同一篇文档，去重后候选文档为 6 篇。只比较文档集合，会漏掉片段替换和顺序变化。若精排输入改变，比较器可保留阶段未定；本轮 r002 统一入口会拒绝这类不满足支持条件的调查。

## 1:40–2:40：看真实复跑，解释“未复现”

查看报告的“真实单变量复跑”，或 JSON 中的 `execution.rerun.rankings`。

实际执行会重新运行检索并核对它与参考轨迹的一致性，再对固定候选片段比较两种排序方式：lexical 使用词面精排，passthrough 保留输入顺序，使用相同输出片段上限。

| 实际策略 | shipping 名次 | coupons 名次 | Hit@1 |
| --- | ---: | ---: | --- |
| lexical | 1 | 3 | true |
| passthrough | 1 | 5 | true |

最终结论是：

```text
not_reproduced_under_tested_change
```

讲解词：

> 注入样本证明系统能识别排名退化。这次真实实验检验“跳过词面精排是否让首位命中下降”，结果没有下降，所以报告如实记录未复现。coupons 的名次确实变差了，但 Hit@1 只看第一名。这次实验也不能证明其他精排变更不会引发故障。

特别注意：故障注入中的人工改序，与真实 lexical → passthrough 是两项不同操作。这里得到的是一次受控验证结果，不是原始故障已修复，也不是精排组件必然无问题。

## 2:40–3:40：重复运行，解释幂等与恢复

原样再运行上述命令，查看终端计数：

```json
{
  "accepted_jobs": 1,
  "evaluation_attempts": 1,
  "evaluation_completed": 1,
  "api_requests": 0
}
```

用户实际目录已验证重复调用后报告完全一致。可以用下面的只读命令查看关键内容：

```powershell
$report = Get-Content .local/my-investigation/investigation.json -Raw -Encoding UTF8 | ConvertFrom-Json
$report.verification
Get-Content .local/my-investigation/job/events.jsonl -Encoding UTF8
```

正常首次运行的事件为 submit_body_entered、executor_accepted、submit_result_SUCCESS、evaluation_started、evaluation_completed；再次调用不增加受理和评测事件。

讲解词：

> DBOS 保存提交步骤，ActionLens 管理提交账本，执行器保存实际结果。重复运行复用已有任务和评测。若执行中断在结果保存之前，只读评测可以重新计算；如果已经保存成功，只补后续报告。它们是不同恢复窗口。

FAILED 执行和旧 REVIEW 状态仍要求核对；不保证所有失败都自动恢复。本机锁只保护本机同目录执行，不代表分布式锁。

## 3:40–4:30：展示故障恢复与 CI 证据

打开上述 GitHub Actions 运行，展示全部步骤成功和证据包 `offline-evidence-windows-py312`。该运行验证代码提交 3cdd627，证据包按配置保留 7 天，预计到 2026-12-08；后续演示需检查是否过期，必要时重新运行验收。

| 实验 | 已核验结果 | 证明的边界 |
| --- | --- | --- |
| 报告写入异常 | 1 条任务、1 次评测，接续报告与再次运行一致 | 评测已保存后可补齐报告；这是异常注入 |
| 提交受理后终止进程 | 提交函数进入 1 次、任务 1 条，核对成功 | 回执丢失时按业务键确认，避免直接重提 |
| 评测结果未保存时终止进程 | 尝试 2 次、完成 1 次、任务 1 条 | 只读评测允许重新计算 |
| 结果消费时终止进程 | 消费读取 2 次，工作流结果与执行器一致 | 消费步骤恢复没有增加评测 |

讲解词：

> CI 在独立 Windows / Python 3.12 环境验证了这些行为。任务不重复，不等于计算只发生一次；不同故障窗口分别计数。25 项单测也通过，但这些不是 36 例准确率或 15 次连续恢复成功的替代证据。

## 4:30–5:00：解释你实现了什么

讲解词：

> 我实现了轨迹可比性检查、按有序片段约束的阶段判断、固定候选对照、输入身份绑定，以及执行状态和报告关联。DBOS 与 ActionLens 提供持久工作流及操作治理能力，我负责接入本地执行器并设计故障验收。当前统一入口使用确定性编排；模型工具调查与策略对照已有独立实验，后续再按任务需要接入完整调查流程。

对“为什么需要模型”的追问，应说明已有实验尚未证明模型优于规则；后续需要能利用额外业务证据的调查任务和独立评测。当前不把模型参与等同于诊断质量提升。

逐函数讲解见 [r002 代码走读与后续开发顺序](r002-code-guide.zh-CN.md)。

## 代码走读顺序

先沿以下主线读，不需要一次读全仓库：

1. [investigate_case.investigate](../tools/investigate_case.py#L95)：总入口与输入身份。
2. [inspect_case](../tools/investigate_case.py#L29) → [compare_case](../evaltrace/batch.py#L66)：为什么能判断精排阶段。
3. [submit_workflow](../tools/submission_worker.py#L100)：成功回执与 UNCERTAIN 的分支。
4. [run_job](../tools/complete_local_rerun.py#L30)：锁、输入匹配、结果复用与可重放策略。
5. [capture](../tools/export_adaptive_rag.py#L12)：真实执行和固定候选实验。
6. [conclusion](../tools/investigate_case.py#L43)：为什么此次返回未复现。

每读一处，回答“输入是什么、保存了什么、什么时候拒绝、重跑时发生什么”，比记住框架名更有用。

## 本次走读后应能回答的三个问题

- 为什么输入轨迹显示精排退化，真实复跑却未复现？因为两项实验的具体操作不同，结论各自依赖对应证据。
- 为什么重复运行不新增任务，崩溃恢复却可能再算一次？任务受理、计算尝试和成功结果持久化是不同状态。
- DBOS 是否管理了整个调查？当前只持久化提交工作流，整个调查由 CLI、提交账本与执行器状态共同接续。

后续开发继续以用户原简历为目标逐项核对：统一持久调查、CI 失败触发、支持范围、评测规模与质量指标都仍需各自实现或验证。本文件不代表这些目标已完成。
