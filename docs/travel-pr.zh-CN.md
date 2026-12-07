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

实际运行记录后续归档于 examples/travel-t006，并关联 GitHub 的具体 PR 和提交。已有本地观测来自 ClauseGuard 77e4cf4199b20ef8db3915922ab81ba27f420993。
