# 第二案例 p06：复用协议，并保持上游丢失阶段未定

后续补齐精排输入及请求关联后，已在 [协议 1.2 验收](rerank-boundary.zh-CN.md) 支持精排边界定位；下文 1.1 原始未定结论及数据不改。

2026-12-10。选取已经观察的失败 p06「报销材料上交了，是不是立刻打款？」。本轮未新增合成故障，没有修改业务逻辑或诊断规则，仅给现有采集函数增加 `case_id` 参数，并从真实历史提交各重新调用一次离线 API。

## 实际运行与结论

| 固定版本 | EXC-003 在召回中 | 在精排结果中 | 在离线生成输入中 | 摘录及引用检查 |
| --- | --- | --- | --- | --- |
| 2e97fee | 是 | 否 | 否 | 失败 |
| ae06edb | 是 | 是 | 是 | 通过 |

这与 n03 不同：n03 的目标在精排后仍在，后来才消失；p06 在精排结果中已缺失。相同的协议 1.1 和核心规则得到覆盖恢复，不将其归因为 `context_assembly`。新增 case_id 参数用于选择不同金标和问题，运行、上下文绑定与片段身份检查均复用同一函数。

失败版本精排首位为 EXC-002，与金标 EXC-003 同属一份文档。文档命中不能证明正确条款已进入上下文；协议 1.1 按精确片段身份核验，避免把同文档的其他条款当作目标。

[恢复 bundle](../examples/context-reuse/recovery-bundle.json) 的时间顺序为历史失败→修复，结果为 improvement。为检验不误判，另用同一批原始响应建立 [健康参照比较](../examples/context-reuse/healthy-reference-bundle.json)：以修复版本为参照比较旧失败版本，报告相对参照的覆盖 regression，但 stage=null、cause=null。这是**反向诊断比较**，不是新 PR 退化，不是额外请求，也不是受控故障注入。

[旧版本实际响应](../examples/context-reuse/failed.json)、[修复版本实际响应](../examples/context-reuse/repaired.json)及两份 [报告](../examples/context-reuse/healthy-reference-report.json)保留索引、精排、最终输入、trace ID、源码、实际运行依赖及采集器身份。两个请求独立，模型 Token 均为 0，本轮新增两次实验 API 请求，无外部模型费用。

不能由这份协议报告声称已确定精排器故障或原始根因。原始取证支持“丢失已发生于精排输出边界”；两版本的搜索词与候选发生变化，修复是业务词汇规则变化，而不是精排算法提升。协议 1.1 当前没有足够的带身份精排输入证据来对上游阶段作通用归因，因此保留阶段未定。

## 兼容性和范围

旧 n03 的原始响应、bundle 和摘要未改。原采集器源码保存为 `examples/generation-context/collector-v1.txt`，旧归档校验明确指向这个历史生产者，避免新采集器版本变化破坏历史来源核对。旧协议 1.0 和 1.1 核心文件本轮均未修改。

这次证明同一 ClauseGuard 管线的第二个已知失败可以使用相同采集器和协议，并且没有被强行归类到新阶段；不是第二条独立业务管线，也不是未见数据泛化实验。尚未支持真实 LLM 的 token 提示词观测、线上语义正确率或模型调查增益。两个案例都来自虚构差旅政策的实际开发 API，不能称为生产故障。

## 复跑

已安装 ClauseGuard 依赖的 Python，在 EvalTrace 根目录使用新目录运行，源码历史需包含两个固定提交：

```powershell
& E:\lfs\agentaidev\ClauseGuard\.venv\Scripts\python.exe -X utf8 -B tools/verify_context_reuse.py --source E:\lfs\agentaidev\ClauseGuard --directory .local/context-reuse-new
python -m evaltrace investigate --bundle examples/context-reuse/healthy-reference-bundle.json --report .local/p06-context-report.json
```

适配入口 `capture_generation_context.capture(..., case_id="p06")`；版本比较入口 `tools/verify_context_reuse.py`；核心判断仍为 `evaltrace.context.compare_context`。CLI 输出未定是预期结果，不应通过添加 p06 特判使其输出上下文阶段。

下一步最小深化是补齐精排输入的片段身份与请求关联，再验证能否支持上游丢失定位；仍需区分阶段证据与原始根因，不增加框架或界面。
