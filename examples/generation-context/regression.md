# EvalTrace 跨管线调查

管线 clauseguard-offline-generation

指标 gold_chunk_coverage_at_generation_input。
最终判断见 final_output，逐案来源见 prediction_sources。参考证据等级来自确定性校验。
策略 rule，执行模式 deterministic。
模型错误 None。

| 样本 | 结果 | 阶段 | 变更假设 | 判断来源 | 参考证据等级 |
| --- | --- | --- | --- | --- | --- |
| n03 | regression | context_assembly | 待核验 | rule | stage_supported |

证据等级表示当前证据满足的检查条件，probability=null。受控复验由适配器生产，来源与哈希见 JSON。
