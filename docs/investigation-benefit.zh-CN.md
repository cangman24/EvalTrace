# EvalTrace 调查收益试测 v1

本轮测量从证据可用到提交结论的一段流程。问题是把现有证据编排成一份报告之后，排查人员能否用更少时间和更少文件定位退化，同时保住定位准确性。复现故障、生成报告和修复代码的用时在计时边界之外。

## 已完成的程序对照

从 M3 冻结的合成受控集选取 8 条，覆盖精排配置变化、召回索引变化、证据缺失、多项变化导致无法归因。每条每种方式运行 6 次，交替先后顺序。两种方式调用相同的确定性诊断，计时包括暖进程内的文件读取、JSON 解析和诊断计算。

| 程序输入 | 每案读取文件 | 结论与冻结标签一致 | 耗时中位数 |
| --- | ---: | ---: | ---: |
| 分开的材料 | 4 | 8/8 | 0.703 ms |
| 聚合证据包 | 1 | 8/8 | 0.303 ms |

文件读取数由输入组织方式决定。毫秒值为此机器单次测量的描述统计，受磁盘缓存和运行环境影响。真人参与者 0，模型 API 请求 0。[原始样本耗时及输入指纹](../examples/investigation-benefit/machine-check.json)

## 真人怎么测

1. 协调人准备两份相同的操作指引，将 `P1` 和 `P2` 各自单独交给一位参与者。参与者使用同一类编辑器和相同操作条件，先用熟悉的 r023 练习一次，熟悉结论字段和计时方式。正式题目和参考答案由协调人保管。
2. 按各自 `observations.csv` 的顺序完成八题。四组题每组有两条同类型案例。P1 先读四条原始材料，P2 先读相同四条的 EvalTrace 报告，剩下四条交换方式。每位参与者每案只看一次。
3. 每题在打开案例第一份材料前开始计时，填完结论、依据和简述后停止。记录秒数和实际打开的不同文件数。原始材料为 `baseline.json`、`candidate.json`、`change.json` 和 `replay.json`。工具组查看 `report.md`，其中可以展开核查同样四份材料。展开报告中的内容仍计为同一个文件。
4. 填 `verdict`、`stage`、`cause`，可用值见下表。缺少足以确定阶段或原因的证据时，对应字段留空。用英文逗号分隔 `references`，引用对应的材料 ID，并在 `rationale` 中用一两句指明相关事实或缺失项。

| 字段 | 可用值 |
| --- | --- |
| `verdict` | `regression`、`unchanged`、`improvement`、`insufficient_evidence` |
| `stage` | `retrieval`、`reranking`、留空 |
| `cause` | `config_change`、`index_change`、`model_change`、`code_change`、留空 |
| `references` | `baseline`、`candidate`、`change`、`replay` |

评分比较每种方式的 8 条记录，分别给出结论完全正确数、同时附齐所需材料引用数、全部用时和通过记录的用时中位数，以及打开文件数中位数。脚本保留理由原文，协调人复核引用是否真的支撑推理过程。两人八题用于小规模试测。若后续报告面向真实业务的排查效率，需要使用尚未接触的真实调查案例和更多参与者。

## 准备和评分

在 EvalTrace 仓库根目录运行。已有 `.local/m3/frozen36` 时可跳过第一行，输出目录需使用新路径。将 `facilitator-key.json` 留给协调人。

```powershell
.\.venv\Scripts\python.exe tools/m3_build.py --directory .local/m3/frozen36
.\.venv\Scripts\python.exe tools/investigation_benefit.py prepare --cases .local/m3/frozen36 --output .local/investigation-benefit/my-pilot
```

两份表都填完并放回协调人本地后运行以下命令，输出同目录的 `human-results.json`。

```powershell
.\.venv\Scripts\python.exe tools/investigation_benefit.py score --directory .local/investigation-benefit/my-pilot
```

[试测设计](../examples/investigation-benefit/plan.json) · [评分和打包入口](../tools/investigation_benefit.py) · [原服务留出集验收](clauseguard-holdout.zh-CN.md)
