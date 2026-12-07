# 当前差旅应用的 PR 回归接入

主案例为 ClauseGuard 开发回归集 t006。上海两晚、每晚 600 元、没有超标审批，当前虚构政策要求可申请 1000 元、自付 200 元。契约核对完整确定性答复，以及 HOT-001、HOT-002 的文档、片段和政策版本。它使用已经观察和修复的业务问题，未增加独立准确率指标。

## 代码与边界

`tools/travel_hotel_case.py` 只适配当前认证 API 和这条离线业务契约。PR 比较、报告绑定与独立复跑继续使用 `tools/clauseguard_pr_gate.py`。导出供业务仓库使用的独立脚本如下。

```powershell
python tools/export_clauseguard_pr_gate.py --case travel-hotel --output .local/evaltrace_pr_gate.py
```

业务仓库使用基线提交中的脚本和依赖锁，在独立进程运行基线、候选实际 API。固定本地测试凭据只用于临时测试应用，模型密钥为空，数据库为内存 SQLite。相同政策和锁文件是此次比较的前提。源码存在未跟踪文件或其他本地改动时拒绝执行。

只有基线通过、候选失败才退出 2 并触发调查。基线失败、语料或依赖变化、接口执行异常均输出 incomplete 和退出 1。调查核对同次产物摘要、PR、两份提交及执行脚本身份，再独立复跑两端。当前证据只支持业务结果比较，阶段保留 null。

首次安装 PR 的基线还没有脚本，工作流会标记安装阶段并跳过比较。接线进入 main 后，用普通 main PR 验证正常、受控退化及修复三条路径，安装阶段不计入有效门禁验收。

## 普通 PR 实际验收

安装通过 [ClauseGuard PR #3](https://github.com/cangman24/ClauseGuard/pull/3) 合入 main，提交为 68e5277。普通 main 草稿 PR #4 在同一政策和依赖下完成三次对照。

| 候选版本 | 门禁结果 | 独立调查 |
| --- | --- | --- |
| 6ee7144 正常文档变更 | 通过，退出 0 | 跳过 |
| 14c6b2a 受控改为按实际支出全额计算 | 退化，退出 2 | 成功复现两端同样的答复差异 |
| 8e59972 回退受控改动 | 通过，退出 0 | 跳过 |

调查使用四个独立 trace ID，包括门禁两次调用和复跑两次调用。三组门禁及复跑共核对八个不同 trace ID，政策树、依赖锁和执行脚本摘要一致。修复版本的双 Python 与 PostgreSQL 常规 CI 全部通过。草稿 PR 在完成后关闭，受控错误未进入 main。

该实验支持所测试代码改动下的业务结果退化与恢复，未从接口答复推断检索或生成根因，stage 保持 null。模型 API 请求为 0。 [运行、提交和摘要清单](../examples/travel-t006/verification.json) · [红灯原始响应](../examples/travel-t006/red-gate.json) · [独立复跑](../examples/travel-t006/red-investigation.json) · [修复响应](../examples/travel-t006/repair-gate.json)

已有本地初始观测来自 ClauseGuard 77e4cf4199b20ef8db3915922ab81ba27f420993。重跑 hosted 产物的核对需使用同一基线提交中的格式化脚本，以匹配报告的执行脚本身份。
