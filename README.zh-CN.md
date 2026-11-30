# EvalTrace

[English](README.md) | **简体中文**

EvalTrace 帮助开发者定位 RAG 评测回退发生在哪个阶段。它对比两份检索轨迹，并在报告里列出支持判断的证据。

## 运行 r001 示例

在仓库根目录用 Python 3.11 或更高版本执行以下命令。对比功能只使用 Python 标准库。

```powershell
python -m evaltrace compare --baseline examples/r001/baseline.json --candidate examples/r001/candidate.json
```

示例问题是「定制商品能不能七天无理由退货」，金标文档是 `return_policy`。

| 轨迹 | 精排前 | 精排后 |
| --- | --- | --- |
| 本地实测基线 | 金标文档排第 2 | 金标文档排第 1 |
| 故障注入副本 | 金标文档缺失 | 金标文档缺失 |

[已保存的报告](examples/r001/report.json) 包含 `verdict: regression_observed`、`stage: retrieval` 以及两次运行的候选列表。证据表明金标文档在精排前就已丢失。要确定具体根因，还需要进一步调查。

想做无退化对照时，把两个输入都设为 `examples/r001/baseline.json`。此时结论为 `no_retrieval_loss_established`。判断逻辑见 [compare()](evaltrace/__main__.py#L6)。

## 重新生成示例轨迹

基线使用 [Adaptive-RAG 的 2a12a62 版本](https://github.com/JEen-wang/Adaptive-rag/tree/2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8) 的检索组件和评测用例。该仓库采用 [MIT 许可证](https://github.com/JEen-wang/Adaptive-rag/blob/2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8/LICENSE)。导出器在本地运行 BM25、hash 向量检索、RRF 融合和词面精排，再生成标注为故障注入的副本。

要重新生成示例，先将该版本的检出目录或解压后的源码放到下方路径。

```powershell
python -m pip install -r requirements-round1.txt
python tools/export_adaptive_rag.py --source .local/Adaptive-rag-2a12a62382a8c3ec033fa9a5b19b9b23b8780ab8 --output-dir examples/r001
```

开发进度和验收条件见 [TASKS.md](TASKS.md)。
