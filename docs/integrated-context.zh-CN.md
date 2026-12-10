# 已整合版本的独立复跑验收

2026-12-10。本轮核查发现，上轮暂未同步的并行提交 e5f3cac 已由后续 cb19363 整合，并发布为 ClauseGuard `f99adefa86e40a6974dfabddb1f4a47319ba8862`。提交祖先检查确认该版本同时包含 e5f3cac 与主证据修复 d344046，无需再次合并。

原始本地目录另有 hybrid.py、test_context_question.py 的未提交改动和新的 p05 数据文件。本轮未修改、暂存、提交或评估这些工作；使用隔离分支及 git archive，验证对象严格为已提交 f99adef。结论不能推广到那个正在变化的工作区。

## 实际验收

- 在隔离目录运行完整原生测试：340 passed、4 skipped、3 xfailed，覆盖率 80.45%。跳过项为 PostgreSQL 专用检查；xfail 只接受 p05/p06/p07 的已知摘录或引用缺口，HTTP 错误、拒答和执行错误仍须失败，意外通过需复核。绿色不等于 16 题全部通过。
- 在独立快照进程调用 16 次认证离线 API，与上轮 c00c39d 的 16 份归档结果比较。仍为 13/16，新增通过与新增退化均为 0，n03、p01/p02 与八条邻近问题保持通过。政策、锁文件、实际运行版本与样本身份一致。
- h022 再实际调用三次 API，基线、追加搜索词、撤回追加均通过。实验共新增 19 次请求，另复用 16 份历史响应；不包含原生 Pytest 的请求。真实模型调用和费用为 0，没有测量人工定位收益。
- 已核实 [f99adef 的主分支 CI](https://github.com/cangman24/ClauseGuard/actions/runs/48345070308) 成功。其历史测评文档记载覆盖率 80.47%，本轮实际输出为 80.45%，分别保留各自口径，不覆盖历史记录。

数据仍是已观察的开发回归，不是独立新测试集。“独立复跑”只表示重新执行固定源码，不表示数据来源独立。[本轮汇总](../examples/integrated-context/summary.json)、[16 次原始结果](../examples/integrated-context/candidate.json)、[h022 三次结果](../examples/integrated-context/h022.json)保留身份与报告摘要。

## 组合行为与证据边界

整合代码对多跳路径把扩展后的搜索文本用于召回，把原问题传给精排与充分性判断；单跳路径保留此前搜索文本精排方式，并保护明确精排后的主候选。不能把该实现概括为所有路径都统一使用原问题精排。

ClauseGuard 的 `eval/baselines/context_question_20261210.json` 还保存 cb19363 的 16 条复验及两次多跳受控对照；cb19363 与 f99adef 的差异仅为测评记录和报告。两次受控对照模拟移除原问题参数，并非实际历史版本重跑。本轮完整测试重新执行正常多跳接口用例，没有重复运行那项注入实验，也不将其计入本轮新增 19 次请求。

## 复跑与下一步

```powershell
& E:\lfs\agentaidev\ClauseGuard\.venv\Scripts\python.exe -X utf8 -B tools/replay_h022_context.py --source E:\lfs\agentaidev\ClauseGuard --revision f99adefa86e40a6974dfabddb1f4a47319ba8862 --directory .local/integration-new
& E:\lfs\agentaidev\ClauseGuard\.venv\Scripts\python.exe -X utf8 -B tools/investigate_h022.py --source E:\lfs\agentaidev\ClauseGuard --revision f99adefa86e40a6974dfabddb1f4a47319ba8862 --output .local/integration-new/h022.json
```

固定提交的快照不包含本地未提交修改。复跑脚本默认比较原补词版本；本轮汇总额外用 `probe_h022.summarize` 对齐上轮主证据修复版本，原始报告均不改。

整合状态已经验收，不再重复开发同一修复。下一项最有价值的工作是给现有证据协议增加“最终送入生成的上下文”观测：区分精排命中与实际进入生成，缺少该观测时保留阶段未定。只先覆盖 n03 和当前管线，不建设新框架或平台。p05 正在另一处开发，本轮不并行修改它。
