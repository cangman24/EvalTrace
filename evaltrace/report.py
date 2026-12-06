"""Render the evidence from a batch comparison as a Chinese Markdown report."""
import html


REASONS = {
    "case_missing_from_one_run": "其中一次运行缺少该样本",
    "missing_or_invalid_trace_lists": "文档候选或排名记录缺失、格式无效",
    "missing_or_invalid_chunk_evidence": "精排输入片段记录缺失、格式无效",
    "inconsistent_trace": "候选、片段与最终排序记录不一致",
    "query_or_gold_mismatch": "问题或金标不一致",
    "rerank_inputs_changed_or_unavailable": "精排输入发生变化，无法固定输入归因",
}
ORIGINS = {"observed": "真实运行", "fault_injected": "故障注入"}


def cell(value):
    text = html.escape(str(value), quote=False)
    for char in ("\\", "|", "*", "_", "`", "[", "]", "#"):
        text = text.replace(char, "\\" + char)
    return text.replace("\r", "").replace("\n", "<br>")


def ordered(values):
    if not isinstance(values, list):
        return "缺少或无效记录"
    return " → ".join(cell(value) for value in values) if values else "空列表"


def render_markdown(report, baseline, candidate):
    lines = ["# EvalTrace 检索回归诊断", "",
             "本报告按文档级 Hit@1 比较两次运行。阶段判断依据输入轨迹生成。", "",
             "| 运行 | 标识 | 来源 | 样本数 |", "| --- | --- | --- | ---: |"]
    for side, name in (("baseline", "基线"), ("candidate", "对照")):
        run = report[side]
        lines.append(f"| {name} | {cell(run['run_id'])} | {cell(ORIGINS.get(run['origin'], run['origin']))} | {run['cases']} |")
    lines += ["", "## 运行可比性", "", "可进行逐样本比较。" if report["comparable"] else "运行存在未声明差异，已暂停逐样本归因。"]
    if report["differences"]:
        lines += ["", "| 差异字段 | 基线 | 对照 | 已声明放行 |", "| --- | --- | --- | --- |"]
        for item in report["differences"]:
            lines.append(f"| {cell(item['field'])} | {cell(item['baseline'])} | {cell(item['candidate'])} | {'是' if item['allowed'] else '否'} |")
    if not report["comparable"]:
        return "\n".join(lines) + "\n"

    counts = report["counts"]
    lines += ["", "## 样本概览", "",
              f"退化 {counts['regression']} 条，改善 {counts['improvement']} 条，Hit@1 不变 {counts['unchanged']} 条，证据不足 {counts['insufficient_evidence']} 条。",
              "", "Hit@1 不变时，其他相关文档仍可能发生名次变化。"]
    if not report["findings"]:
        lines += ["", "本次没有需要展开的退化或证据不足样本。"]

    sources = [
        {case["case_id"]: case for case in run["cases"]}
        for run in (baseline, candidate)
    ]
    for finding in report["findings"]:
        case_id = finding["case_id"]
        pair = [source.get(case_id) for source in sources]
        available = next(case for case in pair if case is not None)
        if finding["verdict"] == "insufficient_evidence":
            title = "证据不足"
            conclusion = REASONS.get(finding.get("reason"), "需要补充运行证据")
        elif finding["stage"] == "retrieval":
            title = "召回阶段退化"
            conclusion = "基线首位为金标，对照运行在进入精排前已经缺少全部金标文档。具体根因需进一步取证。"
        elif finding["stage"] == "reranking":
            title = "精排阶段退化"
            conclusion = "有序候选片段相同，对照运行的首位从金标变为非金标。具体排序原因需定向复跑验证。"
        else:
            title = "Hit@1 退化，阶段未定"
            conclusion = "金标仍在候选中，但有序精排输入变化，现有证据无法单独归因给精排。"
        lines += ["", f"## {cell(case_id)} · {title}", "",
                  f"问题　{cell(available.get('query', '缺少记录'))}", "",
                  f"金标文档　{ordered(available.get('gold_doc_ids'))}", "",
                  conclusion, "",
                  "| 证据（从前到后） | 基线 | 对照 |", "| --- | --- | --- |"]
        for field, label in (("pre_rerank", "精排前文档"), ("post_rerank", "精排后文档")):
            values = [ordered(case.get(field)) if case is not None else "缺少样本" for case in pair]
            lines.append(f"| {label} | {values[0]} | {values[1]} |")
        chunks = [case.get("pre_rerank_chunks") if case is not None else None for case in pair]
        if all(isinstance(value, list) for value in chunks):
            same = chunks[0] == chunks[1]
            lines += ["", f"有序片段输入{'一致' if same else '存在变化'}。", "",
                      "| 位置 | 基线片段（所属文档） | 对照片段（所属文档） |", "| ---: | --- | --- |"]
            for index in range(max(len(value) for value in chunks)):
                values = []
                for group in chunks:
                    chunk = group[index] if index < len(group) else None
                    values.append(cell(f"{chunk.get('chunk_id')} ({chunk.get('doc_id')})")
                                  if isinstance(chunk, dict) else "缺少或无效记录")
                lines.append(f"| {index + 1} | {values[0]} | {values[1]} |")
        else:
            lines += ["", "有序片段记录缺失，需补充后核对精排输入。"]
    return "\n".join(lines) + "\n"
