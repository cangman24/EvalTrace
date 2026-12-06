"""Kill the complete investigation in three windows, five trials per window."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from time import perf_counter

from investigate_case import ROOT, read, save
from verify_execution_recovery import kill_at


def trial(source, bundle, root, stage, number):
    directory = root / f"{stage}-{number}"
    directory.mkdir(parents=True)
    (directory / "job").mkdir()
    (directory / "pause").touch()
    (directory / "pause-at").write_text(stage, encoding="utf-8")
    command = [sys.executable, str(ROOT / "tools/m1_investigation.py"),
               "--source", str(source), "--bundle", str(bundle), "--directory", str(directory)]
    watch = directory / "job" if stage == "submission" else directory
    point = {"submission": "executor_accepted", "execution": "execution_capture_done",
             "result": "evaluation_result_observed"}[stage]
    kill_at(command, watch, "terminated", point)
    (directory / "pause").unlink()
    (directory / "pause-at").unlink()
    started = perf_counter()
    for label in ("recovered", "replayed"):
        with (directory / (label + ".log")).open("w", encoding="utf-8") as stream:
            subprocess.run(command, cwd=ROOT, check=True, timeout=70,
                           stdout=stream, stderr=subprocess.STDOUT)
        if label == "recovered":
            resumed_ms = round((perf_counter() - started) * 1000)
            original = read(directory / "investigation.json")
    if read(directory / "investigation.json") != original:
        raise AssertionError("Replay changed the completed investigation")
    counts = Counter(json.loads(line)["event"] for line in
                     (directory / "job/events.jsonl").read_text(encoding="utf-8").splitlines())
    with closing(sqlite3.connect(directory / "job/executor.sqlite")) as db:
        jobs = db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        succeeded = db.execute("SELECT COUNT(*) FROM executions WHERE status='SUCCEEDED'").fetchone()[0]
    expected_attempts = 2 if stage == "execution" else 1
    if jobs != 1 or succeeded != 1 or counts["evaluation_started"] != expected_attempts:
        raise AssertionError({"jobs": jobs, "succeeded": succeeded, "events": dict(counts)})
    if counts["submit_body_entered"] != 1 or original["verdict"] != "reproduced_under_tested_change":
        raise AssertionError("Submission or final result did not meet acceptance")
    result = {"stage": stage, "trial": number, "recovered": True, "accepted_jobs": jobs,
              "evaluation_attempts": counts["evaluation_started"], "successful_results": succeeded,
              "duplicate_jobs": jobs - 1, "restart_to_success_ms": resumed_ms, "api_requests": 0}
    save(directory / "verification.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--directory", type=Path, required=True)
    args = parser.parse_args()
    root = args.directory.resolve()
    root.mkdir(parents=True, exist_ok=False)
    results = []
    failures = []
    with ThreadPoolExecutor(max_workers=3) as executor:
        futures = {executor.submit(trial, args.source.resolve(), args.bundle.resolve(), root, stage, number):
                   (stage, number) for stage in ("submission", "execution", "result") for number in range(1,6)}
        for future in as_completed(futures):
            stage, number = futures[future]
            try:
                result = future.result()
                results.append(result)
                print(json.dumps(result), flush=True)
            except Exception as error:
                failures.append({"stage": stage, "trial": number, "error": type(error).__name__, "detail": str(error)})
            save(root / "summary.json", {"planned": 15, "recovered": len(results),
                 "failed": len(failures), "results": results, "failures": failures, "api_requests": 0})
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
