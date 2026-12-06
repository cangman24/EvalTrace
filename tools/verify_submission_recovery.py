"""Verify the receipt-loss recovery path using local SQLite executor state."""
import argparse
from contextlib import closing
from collections import Counter
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    args = parser.parse_args()
    directory = args.directory.resolve()
    if directory.exists():
        parser.error("Use a new experiment directory")
    directory.mkdir(parents=True)
    root = Path(__file__).resolve().parents[1]
    command = [sys.executable, str(root / "tools/submission_worker.py"), "--directory", str(directory)]
    with (directory / "first.log").open("w", encoding="utf-8") as log:
        child = subprocess.Popen(command, cwd=root, stdout=log, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic()+35
            while True:
                path = directory / "events.jsonl"
                if path.exists() and "executor_accepted" in path.read_text(encoding="utf-8"):
                    break
                if child.poll() is not None:
                    raise RuntimeError(f"Worker stopped early; inspect {directory / 'first.log'}")
                if time.monotonic() > deadline:
                    raise TimeoutError("No acceptance event")
                time.sleep(0.05)
        finally:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=5)
    time.sleep(1)
    (directory / "release").touch()
    for name in ("recovered", "completed-replay"):
        with (directory / f"{name}.log").open("w", encoding="utf-8") as log:
            subprocess.run(command, cwd=root, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=40)
    events = [json.loads(line) for line in (directory/"events.jsonl").read_text(encoding="utf-8").splitlines()]
    counts = Counter(row["event"] for row in events)
    expected = Counter(submit_body_entered=1, executor_accepted=1, submit_result_UNCERTAIN=1,
                       receipt_found=1, reconciled_success=1)
    if counts != expected:
        raise AssertionError(f"Unexpected calls: {dict(counts)}")
    with closing(sqlite3.connect(directory/"executor.sqlite")) as connection:
        jobs = connection.execute("SELECT operation_id, job_id FROM jobs").fetchall()
    receipt = json.loads((directory/"receipt.json").read_text(encoding="utf-8"))
    if jobs != [("r002-rerun-001", "job-r002")] or receipt["status"] != "SUCCESS":
        raise AssertionError("Executor records or receipt did not match")
    summary = {
        "scenario": "local_executor_simulation",
        "interruption": "killed_after_acceptance_before_receipt",
        "executions": dict(counts),
        "external_jobs": len(jobs),
        "receipt_status": receipt["status"],
        "api_requests": 0,
    }
    (directory/"verification.json").write_text(json.dumps(summary,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(summary,indent=2))


if __name__ == "__main__":
    main()
