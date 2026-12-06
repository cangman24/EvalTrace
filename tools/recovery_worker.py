"""DBOS worker for the read-only recovery experiment."""
import argparse
import json
import os
from pathlib import Path
import sys
import time

from dbos import DBOS, SetWorkflowID

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evaltrace.batch import compare_runs


def event(directory, name):
    with (Path(directory) / "events.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"event": name, "pid": os.getpid()}) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


@DBOS.step()
def read_traces(baseline, candidate, directory):
    pair = [
        json.loads(Path(path).read_text(encoding="utf-8"))
        for path in (baseline, candidate)
    ]
    event(directory, "read_completed")
    return pair


@DBOS.step()
def diagnose(pair, directory):
    event(directory, "diagnose_started")
    deadline = time.monotonic() + 45
    while not (Path(directory) / "release").exists():
        if time.monotonic() > deadline:
            raise TimeoutError("Recovery experiment was not released")
        time.sleep(0.05)
    result = compare_runs(*pair)
    event(directory, "diagnose_completed")
    return result


@DBOS.workflow()
def investigation(baseline, candidate, directory):
    return diagnose(read_traces(baseline, candidate, directory), directory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--baseline", required=True, type=Path)
    parser.add_argument("--candidate", required=True, type=Path)
    args = parser.parse_args()
    directory = args.directory.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    DBOS(config={
        "name": "evaltrace-read-recovery",
        "system_database_url": "sqlite:///" + (directory / "workflow.sqlite").as_posix(),
        "application_version": "read-recovery-v1",
        "executor_id": "local",
        "enable_otlp": False,
    })
    DBOS.launch()
    try:
        workflow_id = "read-only-diagnosis"
        if DBOS.get_workflow_status(workflow_id) is None:
            with SetWorkflowID(workflow_id):
                handle = DBOS.start_workflow(
                    investigation, str(args.baseline.resolve()), str(args.candidate.resolve()), str(directory)
                )
        else:
            handle = DBOS.retrieve_workflow(workflow_id)
        result = handle.get_result()
        (directory / "report.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    finally:
        DBOS.destroy()


if __name__ == "__main__":
    main()
