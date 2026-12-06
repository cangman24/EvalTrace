"""Verify acceptance recovery followed by real r002 evaluation and result replay."""
import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--source", required=True, type=Path)
    args = parser.parse_args()
    directory = args.directory.resolve()
    if directory.exists():
        parser.error("Use a fresh experiment directory")
    subprocess.run([sys.executable,str(ROOT/"tools/verify_submission_recovery.py"),
                    "--directory",str(directory)],cwd=ROOT,check=True,timeout=90)
    command = [
        sys.executable,str(ROOT/"tools/complete_local_rerun.py"),
        "--directory",str(directory),"--source",str(args.source.resolve()),
        "--reference-run",str(ROOT/"examples/diagnosis-smoke/baseline.json"),
    ]
    for name in ("execute","replay"):
        with (directory/f"{name}.log").open("w",encoding="utf-8") as log:
            subprocess.run(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=45)
    events=[json.loads(row) for row in (directory/"events.jsonl").read_text(encoding="utf-8").splitlines()]
    counts=Counter(row["event"] for row in events)
    assert counts["submit_body_entered"]==1 and counts["evaluation_started"]==1 and counts["evaluation_completed"]==1, counts
    with closing(sqlite3.connect(directory/"executor.sqlite")) as connection:
        assert connection.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]==1
        assert connection.execute("SELECT status FROM executions").fetchall()==[("SUCCEEDED",)]
        stored=json.loads(connection.execute("SELECT result_json FROM executions").fetchone()[0])
    result=json.loads((directory/"result.json").read_text(encoding="utf-8"))
    assert result==stored and result["case_id"]=="r002"
    assert result["rerun"]["rankings"]["lexical"]["hit_at_1"]
    assert result["rerun"]["rankings"]["passthrough"]["hit_at_1"]
    summary={
        "submission_executions":counts["submit_body_entered"],
        "accepted_jobs":1,"evaluation_executions":counts["evaluation_started"],
        "status":result["status"],"repeat_execution_reused_result":True,
        "api_requests":0,
    }
    (directory/"full-verification.json").write_text(json.dumps(summary,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(summary,indent=2))


if __name__=="__main__":
    main()
