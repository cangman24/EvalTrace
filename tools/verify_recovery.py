"""Kill a local DBOS worker mid-step and verify its persisted recovery."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evaltrace.batch import compare_runs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    args = parser.parse_args()
    directory = args.directory.resolve()
    if directory.exists():
        parser.error("Use a new experiment directory to keep previous evidence")
    directory.mkdir(parents=True)
    root = Path(__file__).resolve().parents[1]
    baseline = root / "examples/diagnosis15/baseline.json"
    candidate = root / "examples/diagnosis15/candidate.json"
    command = [sys.executable, str(root / "tools/recovery_worker.py"), "--directory", str(directory),
               "--baseline", str(baseline), "--candidate", str(candidate)]
    with (directory / "first.log").open("w", encoding="utf-8") as log:
        child = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, cwd=root)
        try:
            deadline = time.monotonic() + 35
            while True:
                events = directory / "events.jsonl"
                if events.exists() and "diagnose_started" in events.read_text(encoding="utf-8"):
                    break
                if child.poll() is not None:
                    raise RuntimeError(f"Worker exited early; inspect {directory / 'first.log'}")
                if time.monotonic() > deadline:
                    raise TimeoutError("Worker did not reach the interruption point")
                time.sleep(0.05)
        finally:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=5)
    (directory / "release").touch()
    for name in ("recovered", "completed-replay"):
        with (directory / f"{name}.log").open("w", encoding="utf-8") as log:
            subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=True, cwd=root, timeout=40)
    events = [json.loads(line) for line in (directory / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    counts = Counter(event["event"] for event in events)
    if counts != Counter(read_completed=1, diagnose_started=2, diagnose_completed=1):
        raise AssertionError(f"Unexpected execution counts: {dict(counts)}")
    read = lambda path: json.loads(path.read_text(encoding="utf-8"))
    if read(directory / "report.json") != compare_runs(read(baseline), read(candidate)):
        raise AssertionError("Recovered report differs from direct diagnosis")
    summary = {"storage": "sqlite", "interruption": "process_killed_during_diagnose",
               "executions": dict(counts), "report_matches_direct": True, "api_requests": 0}
    (directory / "verification.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
