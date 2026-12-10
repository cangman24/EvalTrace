# 协议 1.2：把精排输入和输出绑定到同一次调用

2026-12-10。本轮复用已知 p06 的两个真实历史版本，补齐精排输入证据，不修改 ClauseGuard 业务代码、政策、样本或诊断金标。

## 新增字段与判断

协议 1.2 沿用 1.1 的“生成输入金标片段覆盖”指标，不混入 Hit@1 或语义准确率。新 `rerank_observation` 包含 run_id、case_id、原问题、trace_id、调用 ID、实际 ranking_query、top_n 及有序 input_chunks/output_chunks。输入输出均用索引中的完整片段身份、版本和内容摘要校验；排序查询可以包含搜索补词，不强行等同于原问题。

`rerank_boundary` 内容寻址记录关联两份运行摘要，且实际输出必须与对应 case 的 reranked_chunks 一致，输出不得包含输入之外的片段，不得超过 top_n。本切片只接一个明确精排调用，多个或未知调用不通过当前适配器。

基线生成输入包含金标、候选生成输入缺失时，若同一次候选精排调用的输入含金标、输出不含金标，支持阶段 `reranking`。若精排输出含金标但生成输入缺失，则支持 `context_assembly`。缺少/错绑输入、记录未关联、片段身份错误、重复、非法预算或输出不属于输入时，保留覆盖退化这一观察，stage=null；运行不可比时不输出逐案归因。若金标在精排输入里已缺失，本轮不猜测检索阶段。

阶段仅定位“片段在输入→输出哪个边界丢失”，不证明排序算法有缺陷或某项代码是唯一原始根因，cause 仍为 null。与旧版文档 Hit@1 的检索/精排判断不能混用；1.0、1.1 历史规则和报告保持原含义。两种离线调查策略输出新阶段时须引用生成上下文和精排边界两份证据 ID。

## 两次实际请求

使用 git archive 固定版本，每个独立子进程执行一次离线认证 API：

| 提交 | EXC-003 在精排输入 | 在精排输出 | 在生成输入 |
| --- | --- | --- | --- |
| 2e97fee | 是 | 否 | 否 |
| ae06edb | 是 | 是 | 是 |

原问题与政策不变。两个版本的实际排序查询不同；输入候选也发生变化，不能由此认定精排算法变化或算法效果提升。修复来自业务词汇规则，协议报告仅支持边界位置。

[实际失败响应](../examples/rerank-boundary/failed.json)、[实际恢复响应](../examples/rerank-boundary/repaired.json)及 [恢复 bundle](../examples/rerank-boundary/recovery-bundle.json)记录全部身份。以健康版本为参照比较历史失败的 [反向诊断报告](../examples/rerank-boundary/healthy-reference-report.json)从旧 1.1 的 stage=null 升级为 1.2 的 reranking。这一反向比较不是新 PR 退化，不是额外请求，也没有注入故障。实际时间方向仍为历史失败→修复，覆盖指标 improvement。

本轮新增两次实验 API 请求，模型 Token 和外部模型费用为 0；测试中的删字段、错绑、构造上下文丢失仅为反例输入，不算真实服务实验。没有做真实生成模型或人工效率收益实验。结果限于同一管线中的已观察开发问题，不是外部独立样本或生产故障。

## 历史与可信度

旧 n03 的 v1 采集器快照和 p06 的 v2 采集器快照分别保存在各自归档目录。旧响应、bundle 和摘要不改；原 1.1 未定结论继续作为当时证据不足的正确记录保留。

哈希与请求字段证明记录的内部一致性，不能替代来源认证。调用者仍需提供可信版本和金标。本轮仅观测离线生成入口和真实精排函数调用，不代表在线 LLM 最终 token 提示词审计，也不构成任意多跳管线的通用归因保证。

## 复跑

在 EvalTrace 根目录，使用有 ClauseGuard 依赖和固定提交历史的环境，每次使用新目录：

```powershell
& E:\lfs\agentaidev\ClauseGuard\.venv\Scripts\python.exe -X utf8 -B tools/verify_context_reuse.py --source E:\lfs\agentaidev\ClauseGuard --directory .local/rerank-boundary-new --include-rerank
python -m evaltrace investigate --bundle examples/rerank-boundary/healthy-reference-bundle.json --report .local/rerank-report.json
```

核心为 `evaltrace.context.inspect_rerank/compare_rerank` 与协议版本分流；适配器仍为同一 capture 函数，通过 include_rerank 选择是否记录精排调用。下一步优先审视“阶段定位→开发者行动”的最小报告交付，不默认再增加版本或阶段。
