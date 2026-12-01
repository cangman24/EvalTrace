"""Investigate r002 with evidence checks, durable acceptance and a real local rerun."""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from evaltrace.batch import compare_runs
from complete_local_rerun import run_job, source_fingerprint
from local_execution_lock import execution_lock


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def inspect_case(baseline, candidate, case_id):
    if case_id != "r002":
        raise ValueError("This slice supports r002 only")
    report = compare_runs(baseline, candidate)
    if not report["comparable"]:
        raise ValueError("Runs are not comparable; investigate configuration or data changes first")
    findings = [item for item in report["findings"] if item["case_id"] == case_id]
    if len(findings) != 1 or findings[0]["verdict"] != "regression" or findings[0]["stage"] != "reranking":
        raise ValueError("This investigation requires an established fixed-input reranking regression")
    if baseline["origin"] != "observed":
        raise ValueError("A real observed baseline is required for rerun verification")
    return findings[0]


def conclusion(finding, result):
    if result.get("status") != "SUCCEEDED" or result.get("case_id") != finding["case_id"]:
        raise ValueError("Completed rerun does not match the investigated case")
    rerun = result["rerun"]
    if rerun["experiment"] != {
        "variable": "reranker", "baseline": "lexical", "candidate": "passthrough"
    }:
        raise ValueError("Unexpected rerun experiment")
    ranks = rerun["rankings"]
    reproduced = ranks["lexical"]["hit_at_1"] and not ranks["passthrough"]["hit_at_1"]
    return {
        "verdict": "reproduced_under_tested_change" if reproduced else "not_reproduced_under_tested_change",
        "experiment": rerun["experiment"],
        "lexical_hit_at_1": ranks["lexical"]["hit_at_1"],
        "passthrough_hit_at_1": ranks["passthrough"]["hit_at_1"],
        "limitation": "Only lexical versus passthrough was tested; the original failure cause is not established.",
    }


def markdown(report):
    finding = report["finding"]
    result = report["execution"]
    final = report["conclusion"]
    reproduced = final["verdict"] == "reproduced_under_tested_change"
    return "\n".join([
        "# EvalTrace 单案例调查", "",
        f"案例：{report['case_id']}",
        f"基线来源：{report['inputs']['baseline_origin']}",
        f"对照来源：{report['inputs']['candidate_origin']}", "",
        "## 输入轨迹判断", "",
        f"verdict={finding['verdict']}，stage={finding['stage']}。",
        "输入轨迹中基线首位命中、对照首位未命中，两次有序候选片段相同。",
        "该证据支持精排阶段退化，不代表具体故障原因已经查明。", "",
        "## 真实单变量复跑", "",
        f"业务操作：{result['operation_id']}；任务：{result['job_id']}。",
        "回执经过本地执行器记录核对；在同一批候选上比较词面精排与跳过精排。",
        f"词面精排 Hit@1：{final['lexical_hit_at_1']}。",
        f"跳过精排 Hit@1：{final['passthrough_hit_at_1']}。", "",
        "## 调查结论", "",
        "本次策略变更复现了 Hit@1 退化。" if reproduced else "本次策略变更未复现 Hit@1 退化。",
        "原始对照若为故障注入，其人为改序与真实策略切换是不同实验。",
        "本次仅验证 lexical → passthrough，不能据此证明原始故障根因或其他变更无影响。", "",
        "## 复跑与恢复边界", "",
        f"已受理任务 {report['verification']['accepted_jobs']} 条；",
        f"实际评测尝试 {report['verification']['evaluation_attempts']} 次，完成记录 {report['verification']['evaluation_completed']} 次。",
        "重复运行复用执行器完成结果；未完成的本地只读计算可能重新执行，失败记录需核对。",
        "入口使用确定性编排，不调用模型 API。Pydantic AI 策略实验由独立命令提供。",
        "完整证据见 investigation.json、inputs/、job/events.jsonl 与 job/ 中的持久数据库。",
        "",
    ])


def investigate(directory, source, baseline_path, candidate_path, case_id="r002"):
    baseline_bytes, candidate_bytes = baseline_path.read_bytes(), candidate_path.read_bytes()
    baseline, candidate = json.loads(baseline_bytes), json.loads(candidate_bytes)
    finding = inspect_case(baseline, candidate, case_id)
    if not (source / "eval/dataset/rag_eval.jsonl").is_file():
        raise ValueError("Adaptive-RAG source and dataset are required")
    identity = {
        "case_id": case_id,
        "baseline_sha256": hashlib.sha256(baseline_bytes).hexdigest(),
        "candidate_sha256": hashlib.sha256(candidate_bytes).hexdigest(),
        "source_sha256": source_fingerprint(source),
        "experiment": "lexical-vs-passthrough-v1",
    }
    directory.mkdir(parents=True, exist_ok=True)
    control = directory / "control"
    control.mkdir(exist_ok=True)
    with execution_lock(control):
        manifest_path = directory / "manifest.json"
        if manifest_path.exists() and read(manifest_path) != identity:
            raise ValueError("Investigation directory is bound to different inputs; use a new directory")
        inputs = directory / "inputs"
        inputs.mkdir(exist_ok=True)
        if not manifest_path.exists():
            save(manifest_path, identity)
        for name, content in (("baseline.json", baseline_bytes), ("candidate.json", candidate_bytes)):
            path = inputs / name
            if path.exists() and path.read_bytes() != content:
                raise ValueError("Saved input snapshot changed; review before resuming")
            if not path.exists():
                path.write_bytes(content)
        save(directory / "finding.json", finding)

        job = directory / "job"
        job.mkdir(exist_ok=True)
        # Normal submission uses the existing durable workflow without the fault-injection gate.
        (job / "release").touch()
        with (job / "submission.log").open("a", encoding="utf-8") as log:
            subprocess.run(
                [sys.executable, str(ROOT / "tools/submission_worker.py"),
                 "--directory", str(job)], cwd=ROOT, stdout=log,
                stderr=subprocess.STDOUT, check=True, timeout=90,
            )
        result = run_job(job, source, inputs / "baseline.json")
        final = conclusion(finding, result)
        save(job / "result.json", result)
        events = [json.loads(line) for line in (job / "events.jsonl").read_text(encoding="utf-8").splitlines()]
        with closing(sqlite3.connect(job / "executor.sqlite")) as connection:
            jobs = connection.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        verification = {
            "accepted_jobs": jobs,
            "evaluation_attempts": sum(row["event"] == "evaluation_started" for row in events),
            "evaluation_completed": sum(row["event"] == "evaluation_completed" for row in events),
            "api_requests": 0,
        }
        report = {
            "case_id": case_id, "status": "COMPLETED",
            "inputs": {**identity, "baseline_run_id": baseline["run_id"],
                       "candidate_run_id": candidate["run_id"],
                       "baseline_origin": baseline["origin"], "candidate_origin": candidate["origin"]},
            "finding": finding, "execution": result, "conclusion": final,
            "verification": verification,
        }
        save(directory / "investigation.json", report)
        temporary = directory / "report.md.tmp"
        temporary.write_text(markdown(report), encoding="utf-8")
        temporary.replace(directory / "report.md")
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--baseline", type=Path, default=ROOT / "examples/diagnosis-smoke/baseline.json")
    parser.add_argument("--candidate", type=Path, default=ROOT / "examples/diagnosis-smoke/candidate.json")
    parser.add_argument("--case-id", choices=["r002"], default="r002")
    args = parser.parse_args()
    try:
        report = investigate(args.directory.resolve(), args.source.resolve(),
                             args.baseline.resolve(), args.candidate.resolve(), args.case_id)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Investigation failed: {error}\nInspect the output directory; rerun the same command to resume.\n")
    print(json.dumps({key: report[key] for key in ("case_id", "status", "conclusion", "verification")},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
