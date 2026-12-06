"""Execute the accepted local r002 job once and save its real rerun result."""
import argparse
import asyncio
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3

from export_adaptive_rag import capture
from recovery_worker import event
from local_execution_lock import execution_lock

ROOT = Path(__file__).resolve().parents[1]


def source_fingerprint(source):
    files = [
        *source.joinpath("app").rglob("*.py"),
        *source.joinpath("knowledge").rglob("*"),
        source / "eval/dataset/rag_eval.jsonl",
    ]
    digest = hashlib.sha256()
    for path in sorted(path for path in files if path.is_file()):
        digest.update(path.relative_to(source).as_posix().encode())
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def run_job(directory, source, reference_path, comparison_mode='passthrough'):
    # This executor only performs local, read-only retrieval evaluation.
    with execution_lock(directory):
        return _run_job(directory, source, reference_path, comparison_mode)


def _run_job(directory, source, reference_path, comparison_mode='passthrough'):
    reference_bytes = reference_path.read_bytes()
    reference = json.loads(reference_bytes)
    receipt = json.loads((directory / "receipt.json").read_text(encoding="utf-8"))
    if receipt.get("status") != "SUCCESS":
        raise ValueError("The submission must be confirmed before execution")
    operation_id = receipt["result"]["operation_id"]
    job_id = receipt["result"]["job_id"]
    identity = json.dumps({
        "case_id": "r002",
        "reference_sha256": hashlib.sha256(reference_bytes).hexdigest(),
        "source_sha256": source_fingerprint(source),
        "comparison": ["lexical", comparison_mode],
    }, sort_keys=True)
    with closing(sqlite3.connect(directory / "executor.sqlite", timeout=5)) as connection:
        connection.execute("""CREATE TABLE IF NOT EXISTS executions (
            operation_id TEXT PRIMARY KEY, input_identity TEXT NOT NULL,
            status TEXT NOT NULL, result_json TEXT, error_type TEXT)""")
        columns = {row[1] for row in connection.execute("PRAGMA table_info(executions)")}
        if "replay_policy" not in columns:
            connection.execute("ALTER TABLE executions ADD COLUMN replay_policy TEXT NOT NULL DEFAULT 'REVIEW'")
        connection.execute("BEGIN IMMEDIATE")
        accepted = connection.execute("SELECT job_id FROM jobs WHERE operation_id=?", (operation_id,)).fetchone()
        if accepted != (job_id,):
            raise ValueError("Receipt does not match the executor acceptance record")
        existing = connection.execute(
            "SELECT input_identity,status,result_json,replay_policy FROM executions WHERE operation_id=?", (operation_id,)
        ).fetchone()
        if existing:
            if existing[0] != identity:
                raise ValueError("Operation ID is already bound to different execution inputs")
            if existing[1] == "SUCCEEDED":
                return json.loads(existing[2])
            if existing[1] != "RUNNING" or existing[3] != "READ_ONLY":
                raise ValueError(f"Existing execution requires review: {existing[1]}")
            event(directory, "evaluation_reclaimed")
        else:
            connection.execute(
                "INSERT INTO executions (operation_id,input_identity,status,replay_policy) VALUES (?,?,'RUNNING','READ_ONLY')",
                (operation_id, identity),
            )
        connection.commit()

    try:
        event(directory, "evaluation_started")
        options = {} if comparison_mode == "passthrough" else {"comparison_mode": comparison_mode}
        rerun = asyncio.run(capture(source, case_id="r002", reference=reference, **options))
        result = {
            "operation_id": operation_id,
            "job_id": job_id,
            "case_id": "r002",
            "status": "SUCCEEDED",
            "rerun": rerun,
        }
        with closing(sqlite3.connect(directory / "executor.sqlite")) as connection, connection:
            connection.execute(
                "UPDATE executions SET status='SUCCEEDED',result_json=? WHERE operation_id=?",
                (json.dumps(result, ensure_ascii=False), operation_id),
            )
        event(directory, "evaluation_completed")
        return result
    except Exception as exc:
        with closing(sqlite3.connect(directory / "executor.sqlite")) as connection, connection:
            connection.execute("UPDATE executions SET status='FAILED',error_type=? WHERE operation_id=? AND status='RUNNING'",
                               (type(exc).__name__, operation_id))
        raise


def report_markdown(result):
    rerun = result["rerun"]
    ranks = rerun["rankings"]
    rows = [
        "# EvalTrace 定向复跑结果", "",
        f"样本　{result['case_id']}",
        f"任务　{result['job_id']}",
        f"业务操作　{result['operation_id']}", "",
        "提交回执与本地执行器记录一致，任务已完成实际检索复跑。",
        "固定同一批候选片段，对照词面精排与跳过精排。", "",
        "| 策略 | Hit@1 | shipping 名次 | coupons 名次 |",
        "| --- | --- | ---: | ---: |",
    ]
    for mode, label in (("lexical", "词面精排"), ("passthrough", "跳过精排")):
        rank = ranks[mode]
        rows.append(
            f"| {label} | {'命中' if rank['hit_at_1'] else '未命中'} | "
            f"{rank['gold_ranks'].get('shipping', '未检出')} | {rank['gold_ranks'].get('coupons', '未检出')} |"
        )
    changed = ranks["lexical"]["hit_at_1"] != ranks["passthrough"]["hit_at_1"]
    rows += ["", "本次单变量实验" + ("观察到 Hit@1 变化。" if changed else "未观察到 Hit@1 变化。"),
             "此前故障注入演示中人为调整了最终排名。本次真实的策略切换具有独立结果，假设仍需以实际复跑证据判定。",
             "", "完整候选、排名、源版本与参考运行信息见 result.json。"]
    return "\n".join(rows)+"\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--reference-run", required=True, type=Path)
    args = parser.parse_args()
    result = run_job(args.directory.resolve(), args.source.resolve(), args.reference_run.resolve())
    (args.directory/"result.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    (args.directory/"report.md").write_text(report_markdown(result),encoding="utf-8")
    print(json.dumps({key:value for key,value in result.items() if key!="rerun"}))


if __name__ == "__main__":
    main()
