# r002 代码走读与后续开发顺序

本文讲解早期 tools/investigate_case.py 入口。完整持久调查及真实 CI 闭环已在 [M1](m1.zh-CN.md) 交付。

日期：2026-12-01。配合 [整体流程图与五分钟演示](r002-walkthrough.zh-CN.md) 阅读。本轮只整理代码认知和开发顺序，不修改简历或业务实现。

## 先认清四个身份

| 身份 | 当前例子 | 用途 |
| --- | --- | --- |
| case_id | r002 | 数据集中的一个问题，不能单独代表一次调查 |
| 调查输入身份 | manifest.json 中两份轨迹与源码指纹等 | 判断原目录能否继续，防止新输入复用旧结果 |
| operation_id | r002-rerun-001 | 本地受理与执行记录按此键关联 |
| job_id | job-r002 | 执行器的任务回执 |

当前 operation_id、job_id 和提交 workflow_id 是固定实验值，账本按目录隔离。这适用于已验证案例，尚未形成多调查共享账本的身份方案。

## 1. 总入口先检查，再产生任务

打开 [investigate_case.investigate](../tools/investigate_case.py#L95)。

按顺序找到：

1. 读取两份 JSON，调用 inspect_case。
2. 计算 baseline_sha256、candidate_sha256、source_sha256。
3. 获取 control 目录的本机文件锁。
4. 核对 manifest.json，保存 inputs/ 快照及 finding.json。
5. 启动提交 Worker，调用 run_job，再生成结论与报告。

输入不同却沿用原目录时，manifest 身份不匹配会在提交任务之前被拒绝。已有快照内容改变，也会被拒绝。

理解问题：为什么不直接凭 case_id 复用结果？同一个问题可以在不同语料、源码、参考轨迹下运行，结果不一定相同。

这层会保留恢复所需输入，但它本身是普通 CLI 编排，尚无一个持久工作流记录整条调查的所有步骤。

## 2. 用两个条件读懂阶段判断

打开 [compare_case](../evaltrace/batch.py#L66)。先读证据完整性检查，再看下面两组判断。

第一组判断发生了什么：

```python
before = bool(gold.intersection(baseline["post_rerank"][:1]))
after = bool(gold.intersection(candidate["post_rerank"][:1]))
```

r002 的 before 为 True、after 为 False，因此 verdict 为 regression。这里的 gold 是已提供的文档标签集合，不是模型临时判断。

第二组判断允许定位到哪里：

```python
if gold.isdisjoint(candidate["pre_rerank"]):
    result["stage"] = "retrieval"
elif (
    baseline["pre_rerank_chunks"]
    and baseline["pre_rerank_chunks"] == candidate["pre_rerank_chunks"]
    and baseline["pre_rerank"] == candidate["pre_rerank"]
):
    result["stage"] = "reranking"
```

r002 中金标仍在输入，有序片段和文档输入相同，所以命中精排分支。若输入片段或顺序改变，且不满足全金标召回缺失条件，就保留 stage=None。

这一判断还依赖前面的运行可比性、问题与金标一致性、片段到文档映射一致性检查；不能把摘录单独看作全部归因条件。完整性不足返回 insufficient_evidence，含义与“证据齐全但阶段未定”不同。

## 3. 提交工作流解决的是“受理了没有”

打开 [submit_workflow](../tools/submission_worker.py#L100)。

正常分支：

```text
submit_step → SUCCESS → 返回回执
```

提交后失联分支：

```text
submit_step → UNCERTAIN → reconcile_step
                                  ↓
                    按业务键查执行器受理记录
                                  ↓
                    确认已受理，取得核对后的回执
```

ActionLens 的 UNCERTAIN 表示调用副作用尚不能确认，不代表提交失败。直接重复提交可能制造重复任务。核对查询读 jobs 表；查不到时返回 UNKNOWN，不能把“没有查到”直接等同于确定未受理。

DBOS 保存步骤及工作流状态，ActionLens 保存操作账本。两者都不能单独证明评测计算已完成；回执仅证明任务受理。实验 lease_seconds=0.5 是制造故障窗口的设置，不是已完成生产调优。

## 4. 执行器决定“重算还是复用”

打开 [run_job / _run_job](../tools/complete_local_rerun.py#L30)。

先获取执行锁、验证回执与 jobs 表一致，再按 operation_id 查询 executions。分支如下：

| 已有记录 | 当前处理 | 原因 |
| --- | --- | --- |
| 无记录 | 保存 RUNNING + READ_ONLY，再实际执行 | 先留下可恢复的执行身份 |
| 身份不匹配 | 拒绝复用 | 防止旧结果绑定新输入 |
| SUCCEEDED 且身份一致 | 返回 result_json | 结果已保存，无需再次检索 |
| RUNNING + READ_ONLY 且身份一致 | 持锁认领，再运行 | 允许恢复明确的本地只读计算 |
| FAILED 或其他策略 | 拒绝，等待核对 | 不盲目重放失败或未知副作用 |

成功时先在 SQLite 提交 SUCCEEDED 与 result_json，再记录 evaluation_completed 事件。若后面的事件写入出错，异常处理只会修改仍为 RUNNING 的记录，已经提交的成功结果不会被误写为 FAILED。

理解问题：为什么结果保存前杀进程会出现两次 evaluation_started？因为第一次计算没有留下可复用的成功结果，恢复时必须重新计算。任务仍可只有一条。

当前锁保护本机同目录；SQLite 的互斥事务保护记录操作，不表示检索计算与结果提交处于同一个不可分割事务中。

## 5. 导出器保证对照输入可信

打开 [capture](../tools/export_adaptive_rag.py#L12) 和 [verify_reference](../tools/export_adaptive_rag.py#L99)。

实际执行：

```text
读取固定源码的数据集和知识文档
→ BM25 + hash 向量 + RRF 召回
→ lexical 词面精排
→ 核对参考运行与本次轨迹一致
→ 同一候选列表执行 passthrough
→ 返回两种排序结果
```

verify_reference 检查数据集、语料和 pipeline，随后逐项比较 query、gold_doc_ids、pre_rerank、pre_rerank_chunks、post_rerank。参考运行不同就拒绝声称固定输入实验成立。

passthrough 取候选前 N 个片段，再按文档去重；输出上限按片段控制。因此片段数量与最终文档数量可能不同。

这一条本地实验没有使用 BGE 或 Cross-Encoder，不能将第一个项目的模型检索指标移植到这里。

## 6. 结论为什么允许“未复现”

打开 [conclusion](../tools/investigate_case.py#L43)。

关键条件：

```python
reproduced = (
    ranks["lexical"]["hit_at_1"]
    and not ranks["passthrough"]["hit_at_1"]
)
```

r002 实测两边都是 True，因此 reproduced=False，输出 not_reproduced_under_tested_change。

这一结论只针对 lexical → passthrough 的首位命中变化；不评价全部排序质量，也不证明原始故障根因。coupons 从第 3 降到第 5，是另一个可观察到的排名变化。

## 只读查看你的实际状态

在仓库根目录运行，不会创建任务：

```powershell
$report = Get-Content .local/my-investigation/investigation.json -Raw -Encoding UTF8 | ConvertFrom-Json
$report.finding | Select-Object case_id, verdict, stage, baseline_hit_at_1, candidate_hit_at_1
$report.execution | Select-Object operation_id, job_id, status
$report.execution.rerun.rankings | ConvertTo-Json -Depth 5
$report.verification
```

预期 case_id=r002、stage=reranking；execution.status=SUCCEEDED；两种策略 Hit@1 为 True；任务、尝试、完成均为 1，模型 API 请求 0。用户目录的重复调用已核验报告一致，无需为了读代码再运行故障实验。

## 对照原简历，下一步按什么顺序补开发

原简历继续保留。下表是本轮提出的实施顺序，不代表这些功能已经完成，也不自动改变既有时间预算。

| 顺序 | 补齐目标 | 最小实现与验收 | 对应原简历 |
| --- | --- | --- | --- |
| 1 | 统一调查身份与持久工作流 | 仍围绕 r002，给调查与复跑生成可关联的身份，把读取、差异分析、提交、执行和核对组织为持久流程；中断后同一调查可接续，另一调查不误读旧结果 | “读报告—差异分析—提交复跑—结果核对” |
| 2 | CI 失败驱动调查 | 从实际失败运行取得产物与基线，校验来源身份，触发一次调查并上传结果；网络或权限失败明确保留 | “以 CI 失败为触发源” |
| 3 | 完整流程中的模型工具调查 | 复用已有 Pydantic AI 工具和输出约束，限定工具与请求预算，保留确定性基线；以新增可取证任务检验模型是否带来增益 | “多步工具调查” |
| 4 | 评测规模、恢复次数与元回归 | 定义并建设 36 例协议，开发与验收案例分开，按三窗口各 5 次记录恢复；对诊断器引入可控退化并验证拦截能力 | 36 例、15 次恢复、诊断器可回归 |
| 5 | 复用范围与各项效果 | 再验证其他管线、代码/模型/索引变更和完整计分协议，测量 Top-1/Top-3、证据支持率、Token、时延 | 通用接入与原稿效果指标 |

当前推荐的下一开发切片只做第 1 项，保持 r002 作为验收案例，不同时引入 Web 服务、更多业务域或新存储。

36 例和三窗口各 5 次属于可实现的实验规模；62% / 79% / 93%、34/36 等属于待检验效果，不能通过设定目标就保证出现。若结果未达到，记录差距并分析改进空间，不能挑选样本凑分。

Pydantic AI 真实调用需另行核对已有授权和费用预算；本轮文档走读不产生模型调用。

## 读完后的自查

先用自己的话回答三句话：

1. “精排阶段退化”的证据由哪些检查共同支撑？
2. “受理成功”和“评测成功”分别保存在什么地方？
3. 这次未复现，为什么仍然算完成一次有效调查？

能解释这三点，就已经掌握当前主链，再进入统一持久调查的开发会更容易跟上。
