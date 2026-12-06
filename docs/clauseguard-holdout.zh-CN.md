# ClauseGuard 独立业务样本验收 v1

在修改开关实现后、调用服务前，依据 ClauseGuard 原优惠券条款编写并冻结 16 条新问题。样本包含 8 条门槛、4 条使用资格和 4 条叠加或多条件问题。它们未用于开发当前策略，运行前还检查了去标点、去空格、大小写归一后的问题与原 65 条评测查询是否重复。此组为条款改写的小型留出集，覆盖这次改动相关的优惠券场景。

- 样本和口径冻结于 EvalTrace 提交 `34b7366`，见 [样本清单](../examples/clauseguard-holdout-v1/cases.json)。
- 从 ClauseGuard 提交 `2a82d14` 提取完整快照。两组均通过真实 FastAPI `POST /api/v1/chat`，使用独立的内存 SQLite 和离线摘录配置，只切换 `THRESHOLD_ROUTE_ENABLED`。
- 每个问题通过须满足 HTTP 200、未拒答、答案包含所有预先指定的事实，而且每项事实都有对应文档章节的引用。通过事实数用于显示复合题的部分完成情况。
- 模型 API 请求为 0。这里使用基于原文的答案模式，正则与章节引用联合计分。

| 分组 | 关闭 | 开启 |
| --- | ---: | ---: |
| 门槛 | 2/8 | 6/8 |
| 使用资格 | 2/4 | 2/4 |
| 叠加或多条件 | 1/4 | 1/4 |
| **全部问题** | **5/16** | **9/16** |
| 满足答案和引用要求的事实 | 6/19 | 10/19 |

提升来自前四条门槛问题，分别覆盖 NEW10 和 SHIP0。其他 12 条的 HTTP 状态、拒答状态、答案和引用一致。关闭时通过的样本均保持通过。

| 仍未通过的案例 | 观察 |
| --- | --- |
| t05、t06 | 「至少多少元」「凑到多少钱」未触发当前门槛词规则，返回了秒杀条款。 |
| e01、e04 | 领券数量和偏远附加费问题返回叠加条款，漏掉所问限制。 |
| s01 | 摘录正确说明同单使用，响应未附对应引用。 |
| s02、s04 | 复合问题没有覆盖全部事实，缺少部分或全部所需引用。 |

先保留所有失败和样本原文。后续如果根据这些问题修改策略，本组结果可用于回归；修改后的泛化需要另一批尚未看过的查询来估计。调查收益试测记录两种方式的用时、结论质量和查看材料数。[试测协议](investigation-benefit.zh-CN.md)

在 EvalTrace 仓库根目录复跑，使用 ClauseGuard 的虚拟环境。脚本从提交提取临时副本，需要该提交存在于本地 ClauseGuard 仓库。

```powershell
& 'E:\lfs\agentaidev\ClauseGuard\.venv\Scripts\python.exe' tools/eval_clauseguard_holdout.py --source 'E:\lfs\agentaidev\ClauseGuard' --output .local/r023/clauseguard-holdout-replay.json
```

[完整逐案响应和评分](../examples/clauseguard-holdout-v1/report.json)
