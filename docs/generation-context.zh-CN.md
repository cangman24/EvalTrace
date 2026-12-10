# 协议 1.1：观测最终生成输入的片段覆盖

后续 [第二案例 p06 复用验收](context-reuse.zh-CN.md) 已验证上游丢失不会被误判为上下文装配。旧采集器源码快照保留在归档目录，以下首次结果不改。

2026-12-10。本轮将 n03 的最终上下文观测接入 `evaltrace.protocol.diagnose`，通过现有 `investigate` CLI 和 JSON/Markdown 报告使用。ClauseGuard 业务代码及原目录正在进行的 p05 修改均未改动。

## 已交付的变化

协议 1.0 的文档 Hit@1、可比性和受控复验行为保留。显式声明 1.1 与 `gold_chunk_coverage_at_generation_input` 才启用新指标：全部金标片段是否进入观测到的生成输入。不能把它与旧 Hit@1、语义正确率或生产准确率混用。

新片段身份包含 chunk_id、doc_id、clause_id、policy_version、content_sha256；记录索引、精排结果与有序生成上下文。引用扩展可以合法加入同一记录索引中的其他片段，不要求生成上下文只是精排结果的子集。空上下文是合法的已观察空列表，缺少上下文是未观测，二者分别处理。

上下文观测绑定 run_id、case_id、原问题和实际 API trace_id；`generation_context` 内容寻址记录关联两份完整运行摘要。缺少或错误关联、重复或未知片段、内容/版本不匹配、输入或金标不一致均保留证据不足。运行不可比时不输出逐案归因。

当基线具有全部目标片段、候选缺少目标片段，且目标仍在候选精排结果中，报告为 `regression / context_assembly`。该阶段表示丢失发生在这两个观测边界之间；原始故障根因仍为 null。金标已在精排前丢失时，本切片不猜测上下文阶段。1.1 暂不输出受控原始根因，旧版受控归因逻辑仅用于 1.0。

## 实际验收

三个固定 ClauseGuard 提交，各以独立子进程从 git archive 执行一次认证本地 API：

| 版本 | INV-003 在精排结果中 | 进入离线生成输入 | 原始摘录及引用检查 |
| --- | --- | --- | --- |
| 68e5277 | 是 | 是 | 通过 |
| 1d978a6 | 是 | 否 | 失败 |
| f99adef | 是 | 是 | 通过 |

通用规则直接消费 [退化 bundle](../examples/generation-context/regression-bundle.json) 后得到 [context_assembly 报告](../examples/generation-context/regression-report.json)；[修复 bundle](../examples/generation-context/repair-bundle.json) 得到 [覆盖恢复报告](../examples/generation-context/repair-report.json)。没有删除条款或修改回答制造这三个结果。三个请求 trace ID 独立，实际依赖、锁文件、执行器及采集器身份均记录。允许声明 code 变化仅为实验可比性规则，不表示整个版本只改了一项功能。

首次观测在阶段提交 deaa4bd 保留。补齐运行环境与采集器身份后再次执行三次并保存最终归档；本轮实际新增六次实验 API 请求，而非只有三次，均无真实模型请求或费用。单测中的反例是编辑证据构造的测试输入，不冒充真实服务运行。未测人工定位时间收益。

`single_prompt` 与 `multi_step` 调查接线通过离线 FunctionModel 验收，输出受同一确定性规则约束。此处没有证明真实模型或多步调查增益。新增阶段已扩展输出 schema，旧检索阶段枚举仍可使用。

## 观测边界与可信度

当前适配器记录的是 ClauseGuard `_offline_answer` 入口可读取的前六段，是离线摘录路径。片段内容标识针对入口的完整片段，函数随后可能截断摘录文本；没有观测真实 LLM 的 token 化提示词、裁剪后文本或自由生成使用情况。因此不能声称已经支持任意在线模型的最终提示词审计。

输入中有片段，不等于答案正确或引用被正确使用。内容哈希和关联摘要只证明记录内部一致，不能证明生产者可信或来源认证。调用者需提供可信源码及金标参考；本轮只接了一个真实管线、一个已知开发案例，不宣称跨任意框架复用已验证。

## 使用与代码入口

仓库标准库环境可重放归档规则，无需连接业务服务：

```powershell
python -m evaltrace investigate --bundle examples/generation-context/regression-bundle.json --report .local/context-demo/report.json
```

实际采集使用安装 ClauseGuard 依赖的 Python，三个固定提交需在源码仓库历史中，每次使用新目录：

```powershell
& E:\lfs\agentaidev\ClauseGuard\.venv\Scripts\python.exe -X utf8 -B tools/capture_generation_context.py --source E:\lfs\agentaidev\ClauseGuard --directory .local/context-capture-new
```

核心比较在 `evaltrace/context.py`，版本分流在 `evaltrace/protocol.py`，Pydantic AI 结果约束在 `evaltrace/investigator.py`；当前管线只读适配器为 `tools/capture_generation_context.py`。反例测试覆盖缺失与空上下文、跨请求错绑、内容与版本冲突、重复片段、输入不可比、缺少证据关联及上游精排丢失。旧版完整离线验收继续运行。

下一步优先把第二个真实失败接入同一协议，验证新增字段是否可复用；确认价值前不扩大到在线提示词审计或更多框架。
