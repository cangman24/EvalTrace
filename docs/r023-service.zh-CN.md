# r023 原服务端到端验证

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
