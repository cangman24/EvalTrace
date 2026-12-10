# n03 上下文主证据修复

后续已核实并行改动整合到 f99adef，并完成 [固定源码整合验收](integrated-context.zh-CN.md)。下文保留本轮原始版本与结果。

2026-12-09。n03 的 INV-003 已通过精排，却被优先插入的引用条款挤出了最多 6 段的生成上下文。本轮不调整政策、关键词或模型。

候选 A（ClauseGuard `38b8df1`）在所有路径先保留主候选，再追引用。n03 和 16 条开发探针通过了预定指标，但完整测试发现，多跳流式问题「超过提交期限又缺电子票据，还能补报吗？」失去 EXC-002。该候选未合并。第一次完整测试另有一条新增测试缺少必填 score 的构造错误，随后补齐，未放宽业务断言。

候选 B（`c00c39d`）仅保护显式经过精排的主候选。多跳 self-rag 输出没有在该节点经历同一精排步骤，继续沿用原引用遍历。预算保持 6，版本匹配、循环去重和深度上限保留。这是针对现有管线的最小修复，不是通用最优上下文算法；多跳主证据保护仍有深化空间。

| 检查 | 原补词版本 | 最终候选 |
| --- | ---: | ---: |
| 付款触发组 | 4/4 | 4/4 |
| 付款词汇变化组 | 1/4 | 1/4 |
| 触发补词的邻近组 | 3/4 | 4/4 |
| 其他邻近组 | 4/4 | 4/4 |

n03 恢复更正条款，新增退化为 0，p05/p06/p07 仍失败。h022 原题基线、追加搜索词、撤回追加三次请求均通过，保留原有收益。本地 ClauseGuard 完整测试 326 passed、4 skipped，覆盖率 80.45%，包含原多跳流式检查及新增 n03 接口回归。四项 PostgreSQL 检查依赖专用 CI。

## 证据与复跑

[候选 A 原始响应](../examples/context-primary/v1/candidate.json)、[候选 B 原始响应](../examples/context-primary/v2/candidate.json)、[候选 B 汇总](../examples/context-primary/v2/summary.json)和 [h022 复验](../examples/context-primary/h022.json)分别归档。历史探针不改标签、不替换首次失败；这些已观察数据用于开发回归，不再检查新颖性，也不称为独立新评测。

每个候选新调用 16 次本地 API，并复用上轮 16 份归档响应作比较。汇总原字段 `api_post_attempts=32` 表示两边记录总数，不是本轮新请求数；最终汇总额外分列 `new_api_post_attempts=16` 和 `archived_api_responses_reused=16`。两候选加 h022 共新增 35 次实验请求，不含常规 Pytest 请求；均为离线配置，模型请求和费用为 0。不是人工排查提效实验。

候选 A 的旧脚本副本保留在 `examples/context-primary/runner-v1.txt`；其后只给汇总增加新请求/归档复用计数，候选 B 脚本为 `tools/replay_h022_context.py`。原始报告和摘要不改。最早一次使用“新样本探针”命令被 n03 已进入日常测试的新颖性检查拦截，未调用 API，因此改用明确标注开发回归角色的复验入口。

```powershell
& E:\lfs\agentaidev\ClauseGuard\.venv\Scripts\python.exe -X utf8 -B tools/replay_h022_context.py --source E:\lfs\agentaidev\ClauseGuard --revision c00c39d60fdd76e5414f95e0f072c3fbf936c987 --directory .local/context-primary-new
python -m unittest discover -s tests -v
```

从已提交的干净源码快照运行，需有 ClauseGuard 依赖及固定提交历史。核心修改为 ClauseGuard `retrieval_node` 对已精排结果启用 `expand_clause_references(... preserve_primary=True)`；EvalTrace 复用原观察器和评分器，只增加已观察回归的执行入口。

当前成果是对一条实际开发退化完成修复与长期接口回归，并由完整测试否决了一种会损坏多跳依赖的方案。接下来应优先把最终生成上下文纳入可复用证据，减少依赖每个案例的专用脚本；同义问法覆盖和模型收益仍未完成。
