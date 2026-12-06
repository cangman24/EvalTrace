# r023 原服务端到端验证

## 当前业务仓库 ClauseGuard

用户确认当前业务项目为 `E:\lfs\agentaidev\ClauseGuard`。r023 修复已从旧检出目录迁入该仓库，本地提交 `2a82d14`。入口仍为 `POST /api/v1/chat`，通过 `THRESHOLD_ROUTE_ENABLED=true` 启用，默认关闭。

| 查询 | 开关关闭 | 开关开启 |
| --- | --- | --- |
| r023 | HTTP 200，返回秒杀片段，引用「秒杀」 | HTTP 200，返回「满 99 减 10」，引用「新客券 NEW10」 |
| r065 | HTTP 200，返回叠加条款 | 答案与引用一致，秒杀条件仍待独立处理 |

在当前工作树运行全量测试，173 项通过。将 `2a82d14` 单独解包至临时目录后，新增的接口回归也通过，修复可独立复现。实际响应使用本地离线摘录、内存 SQLite 和临时运行目录，模型 API 请求为 0。

在 ClauseGuard 根目录复跑：

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/e2e/test_threshold_route.py
```

[ClauseGuard 实际响应](../examples/r023/clauseguard-service-check.json)

## EvalTrace 本地业务回归检查

EvalTrace 用同一份 ClauseGuard 提交 `2a82d14` 和语料，分别初始化三个隔离的 FastAPI 应用，调用 `POST /api/v1/chat`。先启用门槛策略建立已修复基线，再用候选开关发起对照，最后恢复开关复验。检查要求 HTTP 200、未拒答、包含「满 99 减 10」，并引用 `coupons / 新客券 NEW10`。

| 运行 | 门槛策略 | 答案事实 | 条款引用 | 检查 |
| --- | --- | --- | --- | --- |
| 基线 | 开启 | 满 99 减 10 | 新客券 NEW10 | 通过 |
| 受控候选 | 关闭 | 返回秒杀节选，缺少门槛答案 | 秒杀 | 失败 |
| 恢复 | 开启 | 满 99 减 10 | 新客券 NEW10 | 通过 |

受控候选的回复来自实际接口调用。开关是唯一主动变更的配置，恢复后答案、引用和路由策略与基线一致。报告保留三次回复、引用、事实评分与 trace ID。结论为 `regression`，阶段为 `null`，因为接口证据覆盖最终回答，未采集召回和精排轨迹。另一次让候选保持开启，三次检查均通过。两组模型 API 调用均为 0。

从 EvalTrace 根目录运行，复用 ClauseGuard 的虚拟环境和源码提交。每次使用新的输出文件。

```powershell
& 'E:\lfs\agentaidev\ClauseGuard\.venv\Scripts\python.exe' tools/verify_clauseguard_r023.py --source 'E:\lfs\agentaidev\ClauseGuard' --candidate disabled --output .local/r023/business-gate/my-run.json
```

上述命令预期退出 `2`，表示确认业务退化。用 `--candidate enabled` 跑无退化对照，预期退出 `0`。接口状态异常或基线、恢复验证失败时，退出 `1`，结果视为检查未完成。

[实跑 JSON](../examples/r023/clauseguard-business-gate.json) · [回归命令入口](../tools/verify_clauseguard_r023.py)

### GitHub Actions 调查接线

[ClauseGuard r023 regression 工作流](../.github/workflows/clauseguard-r023.yml)的 `gate` 任务运行接口检查并上传证据。门禁退出 `2` 时，把报告的 SHA-256 作为作业输出交给 `investigate`。调查下载同一次运行的证据，核对摘要、业务样本和 ClauseGuard 提交，重新执行三次接口调用。报告保留两组 trace ID，核对答案、引用、策略以及事实评分，阶段仍为 `null`。

本地已用真实接口验收门禁加调查，六次调用得到两轮一致的「通过、失败、通过」。调查返回 `reproduced_under_tested_change`。

2026-12-02 完成 GitHub 托管验收。两组运行使用同一 EvalTrace 提交 `d3de66c`，通过只读部署密钥检出 ClauseGuard 私有验收分支的 `2a82d14`。

| 运行 | 门禁 | 自动调查 |
| --- | --- | --- |
| [正常组](https://github.com/cangman24/EvalTrace/actions/runs/46692609041) | 通过，退出 0 | 跳过 |
| [受控故障组](https://github.com/cangman24/EvalTrace/actions/runs/46692609320) | 确认退化，退出 2 | 成功，独立复跑确认退化与恢复 |

三份远端产物的 ZIP 摘要均已核对。故障调查引用的摘要与门禁原始报告一致。九次真实接口请求均有独立 trace ID，模型 API 请求为 0。原始 ZIP 和 JSON 归档于本地 `.local/r023/hosted-acceptance/2026-12-02`。托管验证的触发入口是 EvalTrace 的两个验收分支。

在 EvalTrace 根目录用本地门禁报告复验调查。输出文件使用新路径。

```powershell
$gate = '.local/r023/business-gate/my-run.json'
$sha = (Get-FileHash -Algorithm SHA256 -LiteralPath $gate).Hash.ToLowerInvariant()
& 'E:\lfs\agentaidev\ClauseGuard\.venv\Scripts\python.exe' tools/investigate_clauseguard_r023.py --gate $gate --sha256 $sha --source 'E:\lfs\agentaidev\ClauseGuard' --output .local/r023/ci-rehearsal/my-investigation.json
```

### 用 ClauseGuard 的测试 PR 触发

[ClauseGuard 草稿 PR #1](https://github.com/cangman24/ClauseGuard/pull/1) 以测试分支提交 `5e93029` 为基线。每次由 PR 事件触发，使用基线里的 EvalTrace 导出评分器，分别启动基线、候选的 ClauseGuard 应用。两边使用相同知识库树、依赖锁和启用的门槛策略。门禁同时验证「满 99 减 10」和「新客券 NEW10」引用。

| 候选提交 | 实际 API 结果 | PR 检查 |
| --- | --- | --- |
| `41ffc71` 暂时修改门槛匹配词 | 候选返回秒杀条款，缺少正确金额和引用 | [红灯，退出 2](https://github.com/cangman24/ClauseGuard/actions/runs/46795709072) |
| `0aa86ed` 恢复原匹配词 | 候选答出正确金额并引用新客券条款 | [绿灯，退出 0](https://github.com/cangman24/ClauseGuard/actions/runs/46795922986) |

两组报告均保存原始回复、引用、提交 SHA 与 trace ID。已核对四次实际接口调用、两份产物摘要和相同的输入版本，模型 API 请求 0。原始 ZIP 和 JSON 归档于 `.local/r023/pr-acceptance`。工作流触发范围是 ClauseGuard 的测试基线分支。

[本地双提交比较](../tools/clauseguard_pr_gate.py) · [评分器导出命令](../tools/export_clauseguard_pr_gate.py) · [ClauseGuard PR 工作流](https://github.com/cangman24/ClauseGuard/blob/5e9302947c91aa9655cad0d458bffd828ac73abc/.github/workflows/evaltrace-r023.yml)

### 同一个 PR 的回归、调查和复验

[ClauseGuard 草稿 PR #1](https://github.com/cangman24/ClauseGuard/pull/1) 的测试基线更新到 `09c16ec`。门禁和调查在同一次 GitHub Actions 运行中分别执行。调查读取门禁产物，校验 SHA-256、PR 编号及两份提交，再用同一语料、依赖和策略独立调用两次接口。

| PR 候选 | 门禁 | 调查 |
| --- | --- | --- |
| `35a95f8` 受控改动门槛匹配词 | 基线通过，候选错引「秒杀」条款，门禁标红 | 自动启动。独立复跑的答案、引用和评分与门禁一致。 [故障与调查](https://github.com/cangman24/ClauseGuard/actions/runs/46821824188) |
| `1788798` 恢复原匹配词 | 答案「满 99 减 10」与「新客券 NEW10」引用恢复，门禁转绿 | 跳过。 [同一 PR 的修复复验](https://github.com/cangman24/ClauseGuard/actions/runs/46822244033) |

调查报告包含原始和复跑请求的 trace ID。结果为 `reproduced_under_tested_change`，阶段未定。两轮共核对六次接口请求和三份归档，模型 API 请求为 0。原始 ZIP 和 JSON 位于 `.local/r023/pr-investigation`。工作流触发范围为现有 ClauseGuard 测试 PR 分支。

本地复跑时，把两份源码分别检出为报告中的 `09c16ec` 和 `35a95f8`，在 EvalTrace 根目录用下载的红灯报告运行。把两个 checkout 路径替换为实际目录，并使用新的输出文件名。

```powershell
$gate = '.local/r023/pr-investigation/red-r023-evidence.json'
& 'E:\lfs\agentaidev\ClauseGuard\.venv\Scripts\python.exe' tools/clauseguard_pr_gate.py investigate --baseline '<基线 checkout>' --candidate '<故障 checkout>' --repository cangman24/ClauseGuard --pr-number 1 --gate $gate --sha256 ((Get-FileHash -Algorithm SHA256 $gate).Hash.ToLowerInvariant()) --output .local/r023/pr-investigation/local-replay.json
```

[双提交调查入口](../tools/clauseguard_pr_gate.py) · [PR 工作流](https://github.com/cangman24/ClauseGuard/blob/09c16eca7a46fc6f41bdd46b3777b32027ad7895/.github/workflows/evaltrace-r023.yml)

## 历史基线 Adaptive-RAG

在 Adaptive-RAG 本地开发分支 `clauseguard/dev` 的 `7f4bf0b` 中接入门槛查询策略。启动时用章节编号构建查询表。查询明确询问金额门槛并精确匹配唯一章节时，混合召回预留一个候选位，精排在已有候选中把该章节放到首位。通过 `THRESHOLD_ROUTE_ENABLED=true` 启用，默认关闭。

使用 FastAPI TestClient 经实际 `POST /api/v1/chat` 路由调用原应用的依赖容器、LangGraph、检索和响应装配。两组均使用内存 SQLite、hash 向量和词面排序，回答取自原应用的离线资料摘录。生成模型 API 调用为 0。

| 样本 | 关闭开关时的 HTTP 响应 | 开启后的 HTTP 响应 |
| --- | --- | --- |
| r023「NEW10满多少能用」 | 200，引用「秒杀」，摘录中出现另一张券 SHIP0 的「满 59」 | 200，回答含「满 99 减 10」，引用 `coupons_2d68704d_00` 和「新客券 NEW10」 |
| r065「秒杀能用NEW10吗能不能叠加PLUS运费券」 | 200，引用「叠加」，返回 PLUS 券与 NEW10 同单使用条件 | 200，答案、引用、意图和路由策略与关闭时一致 |

r065 原先只摘录叠加规则，秒杀限制仍缺。这个案例验证接入保持原有响应，复合问题的完整回答待独立验收。

原仓库 164 项测试通过，改动文件通过 Ruff 检查。接口回归测试对同一版本分别关闭和打开开关，检查答案、引用及 r065 对照。以下命令从本地运行。

```powershell
Set-Location E:\lfs\agentaidev\Adaptive-rag
.\.venv\Scripts\python.exe -m pytest -q tests/e2e/test_threshold_route.py
```

[实际接口响应](../examples/r023/service-check.json) · [检索批量复跑证据](../examples/r023/verification.json)

[ClauseGuard 16 条独立样本验收](clauseguard-holdout.zh-CN.md)记录扩展到新问题后的对照结果。
## r023 离线门禁加固

2026-12-06 固定评分契约 `r023-offline-excerpt-v2`。r023 的完整答复须匹配已审核的政策摘录或四种简短金额写法，允许 Unicode 标点和空白归一。引用同时核对文档、章节、document_id 和 chunk_id。答复中的额外说明也参与检查，否定、矛盾和错误引用样本均会失败。该契约用于当前离线摘录路径，自由生成回答需要单独制定评分口径。其他业务样本继续使用各自原有评分规则。

从 EvalTrace 根目录运行一次自验收，输出目录需使用新名称。

```powershell
python tools/verify_business_gate.py --directory .local/business-gate-demo
```

命令仅使用 Python 标准库和已归档响应。预期为 11 条评分用例、12 条 CLI 状态检查及 2 个被拒的错误评分器。门禁正常通过退出 0，已确认退化退出 2，输入、来源或控制组不足退出 1。每次均重新读取原始 answer 与 citations 评分，报告中已有的 passed 标志不参与最终判定。

已用实现提交 06b66fb 的 git archive 和新建的 venv --without-pip 环境复跑该命令，全部检查通过。该体验命令无需安装第三方包。完整 51 项单测及业务接口复验使用各自原有依赖环境。

`python -m evaltrace gate` 接收 `--input`、`--expected-sha256`、`--expected-revision` 和 `--report`。调用方须从选定的 CI 上游输出或受控本地执行取得预期摘要与源码版本。读取入口还核对当前契约、评分器、接口执行脚本，以及固定政策和依赖锁的摘要。三个接口响应须具备独立 trace ID。当前门禁报告保存三次开关值，运行方式为 offline_extractive。

`source_verification=matched_caller_references` 表示与调用方提供的参考相符。调用方需负责参考的可信来源，自行声明字段及重算哈希不足以证明真实执行。本轮只加固 r023 业务门禁，通用证据协议的生产者认证仍待后续设计。旧 v1 记录继续归档，缺少本轮评分身份的记录在新 gate 入口返回 incomplete。旧调查入口读取历史记录时也会重新核对答案评分。

两组新接口复验从 ClauseGuard `2a82d14` 提取临时快照。正常组为通过、通过、通过，退化组为通过、失败、通过，共六个独立 trace ID，模型 API 请求为 0。日常业务工作树的差旅改动需单独验收。 [接口原始响应与门禁结果](../examples/r023/gate-service-v2.json) · [离线反例与退出状态](../examples/r023/gate-acceptance.json) · [核心评分与证据读取](../evaltrace/business.py)
