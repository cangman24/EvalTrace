# EvalTrace

[English](README.md) | **简体中文**

面向 RAG 应用开发者的回归检查与证据复验工具。比较应用变更前后的检索轨迹或业务回答，核对支持判断的证据，并记录受控复跑结果。

## 快速体验

使用 Python 3.12，从仓库根目录执行。体验命令只用标准库，输入为仓库内保存的接口响应和标明来源的反例。

```powershell
python -m evaltrace --version
python tools/verify_business_gate.py --directory .local/business-gate-demo
```

预期输出为 11 条答案与引用评分用例、12 条门禁状态检查和 2 个被拦截的错误评分器。每次运行使用新输出目录。打开目录内的 `summary.json` 查看全部检查，`contradictory_answer-result.json` 展示矛盾答案被判退化，`unknown_source-result.json` 展示缺少调用方参考时保留未完成状态。

该命令重放已归档材料。实际调用 ClauseGuard 接口的复跑需要指定版本源码和业务依赖，见[详细命令](docs/usage.zh-CN.md)。

## 已验证的能力

| 能力 | 证据 |
| --- | --- |
| 检查精排与生成输入的片段边界，证据缺失时保留未定 | [协议 1.1 上下文](docs/generation-context.zh-CN.md)及[1.2 精排调用验收](docs/rerank-boundary.zh-CN.md) |
| 将当前差旅已观察错答定位到候选遗漏，复验后修复并纳入常规测试 | [h022 取证与修复](docs/h022.zh-CN.md)；[新问法验证发现副作用](docs/h022-probe.zh-CN.md) |
| 当前 ClauseGuard 普通 PR 的差旅回答检查与失败独立复跑 | [t006 接入、红灯与修复验收](docs/travel-pr.zh-CN.md) |
| r023 离线业务门禁核对完整答复、具体引用和运行身份 | [评分反例](examples/r023/gate-acceptance.json)及[六次实际接口请求](examples/r023/gate-service-v2.json) |
| 对齐两次检索运行，检查可比性和有序候选，保留阶段未定 | [逐案报告](examples/diagnosis15/report.md)及[证据协议](docs/m2.zh-CN.md) |
| 持久调查处理丢失回执、计算中断和结果重复读取 | [15 次实验记录](examples/m3/results/recovery15.json)，15 个任务、20 次计算尝试、15 份成功结果 |
| 将真实错答转为修复与日常测试 | [r045 物流改派调查与修复](docs/r045.zh-CN.md) |

命令行和 JSON／Markdown 报告是当前使用入口。通用轨迹判定与执行适配的支持范围分别见[版本说明](docs/releases/v0.1.0.md)。r023 自动调查已通过测试 PR 验收，接入记录见[服务验收](docs/r023-service.zh-CN.md)。

## 结果的解释范围

r023 契约用于固定政策下的离线摘录回答。证据摘要验证内容及关联是否一致，调用方负责提供可信的预期参考。恢复实验适用于本地只读评测和相同持久存储，计算允许重跑。

历史 36 条受控开发案例的真实模型复验对应 `87194eb`，规则、单次模型、多步工具分别为 36/36、32/36、28/36。当前版本的独立模型收益和人工定位提效仍待实测。[实验口径与失败记录](docs/m3.zh-CN.md)

## 继续使用

- [固定版本与交付范围](docs/releases/v0.1.0.md)
- [批量比较、定向复跑和恢复命令](docs/usage.zh-CN.md)
- [r023 业务事实、契约和接口验收](docs/r023-service.zh-CN.md)
- [开发进度](TASKS.md)

安装 `requirements-round4.txt` 后可运行全部单测。GitHub 的 [Offline acceptance](.github/workflows/offline-acceptance.yml) 另外检出固定版本公开源码，执行离线诊断与进程恢复验收。实际托管结果见 [Actions](https://github.com/cangman24/EvalTrace/actions/workflows/offline-acceptance.yml)。
