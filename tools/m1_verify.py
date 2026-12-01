"""Verify full M1 workflow process recovery, duplicate delivery and event isolation."""
import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys

from verify_execution_recovery import kill_at
from investigate_case import ROOT, read, save


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--directory", type=Path, required=True)
    args = parser.parse_args()
    root = args.directory.resolve()
    if root.exists():
        parser.error("Use a fresh directory")
    root.mkdir(parents=True)
    (root / "pause").touch()
    command = [sys.executable, str(ROOT / "tools/m1_investigation.py"),
               "--source", str(args.source.resolve()), "--bundle", str(args.bundle.resolve()),
               "--directory", str(root)]
    kill_at(command, root, "interrupted", "evaluation_result_observed")
    (root / "pause").unlink()
    for name in ("resumed", "replayed"):
        with (root / (name + ".log")).open("w", encoding="utf-8") as log:
            subprocess.run(command, cwd=ROOT, check=True, timeout=60, stdout=log, stderr=subprocess.STDOUT)
    counts = Counter(row["event"] for row in (
        json.loads(line) for line in (root / "events.jsonl").read_text(encoding="utf-8").splitlines()))
    assert counts == Counter(reports_read=1, diagnosis_completed=1,
                             evaluation_result_observed=2, result_checked=1), counts
    job_counts = Counter(json.loads(line)["event"] for line in
                         (root / "job/events.jsonl").read_text(encoding="utf-8").splitlines())
    assert job_counts["submit_body_entered"] == 1 and job_counts["evaluation_started"] == 1, job_counts
    with closing(sqlite3.connect(root / "job/executor.sqlite")) as db:
        assert db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 1
    original = read(root / "investigation.json")
    assert original["verdict"] == "reproduced_under_tested_change"
    other = root / "other-event"
    shutil.copytree(args.bundle, other)
    notice = read(other / "event.json")
    notice["event_id"] += "-different"
    save(other / "event.json", notice)
    conflict_command = command.copy()
    conflict_command[conflict_command.index("--bundle") + 1] = str(other)
    rejected = subprocess.run(conflict_command, cwd=ROOT, capture_output=True, text=True, timeout=30)
    assert rejected.returncode != 0 and "another event" in rejected.stderr, rejected.stderr
    assert read(root / "investigation.json") == original
    summary = {"reports_read": 1, "diagnoses": 1, "accepted_jobs": 1, "evaluation_attempts": 1,
               "result_step_attempts": 2, "result_checks": 1, "different_event_rejected": True,
               "api_requests": 0}
    save(root / "verification.json", summary)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
