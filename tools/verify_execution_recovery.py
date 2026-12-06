"""Verify execution crash recovery and durable consumption of an existing result."""
import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]


def run_logged(command,directory,name):
    with (directory/f"{name}.log").open("w",encoding="utf-8") as log:
        subprocess.run(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=45)


def kill_at(command,directory,name,event_name):
    with (directory/f"{name}.log").open("w",encoding="utf-8") as log:
        child=subprocess.Popen(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
        try:
            deadline=time.monotonic()+35
            while True:
                path=directory/"events.jsonl"
                if path.exists() and event_name in path.read_text(encoding="utf-8"):
                    break
                if child.poll() is not None:
                    raise RuntimeError(f"Probe exited early; inspect {name}.log")
                if time.monotonic()>deadline:
                    raise TimeoutError(event_name)
                time.sleep(0.05)
        finally:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=5)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory",type=Path,required=True)
    parser.add_argument("--source",type=Path,required=True)
    args=parser.parse_args()
    directory=args.directory.resolve()
    if directory.exists():
        parser.error("Use a fresh experiment directory")
    directory.mkdir(parents=True)
    # Seed a previously confirmed acceptance. Submission recovery has a separate verifier.
    with closing(sqlite3.connect(directory/"executor.sqlite")) as connection,connection:
        connection.execute("CREATE TABLE jobs (operation_id TEXT PRIMARY KEY,job_id TEXT)")
        connection.execute("INSERT INTO jobs VALUES ('r002-rerun-001','job-r002')")
    (directory/"receipt.json").write_text(json.dumps({
        "status":"SUCCESS","result":{"operation_id":"r002-rerun-001","job_id":"job-r002"}
    }),encoding="utf-8")
    probe=[sys.executable,str(ROOT/"tools/execution_recovery_probe.py"),
           "--directory",str(directory)]
    kill_at(probe+["--mode","interrupt-execution","--source",str(args.source.resolve())],
            directory,"execution-killed","capture_ready_before_commit")
    execute=[sys.executable,str(ROOT/"tools/complete_local_rerun.py"),"--directory",str(directory),
             "--source",str(args.source.resolve()),"--reference-run",
             str(ROOT/"examples/diagnosis-smoke/baseline.json")]
    run_logged(execute,directory,"execution-recovered")
    consume=probe+["--mode","consume"]
    kill_at(consume,directory,"consumer-killed","consumer_read_result")
    (directory/"allow-consume").touch()
    run_logged(consume,directory,"consumer-recovered")
    run_logged(consume,directory,"consumer-completed-replay")
    run_logged(execute,directory,"execution-completed-replay")
    read=lambda path:json.loads(path.read_text(encoding="utf-8"))
    counts=Counter(row["event"] for row in (
        json.loads(line) for line in (directory/"events.jsonl").read_text(encoding="utf-8").splitlines()
    ))
    assert counts["evaluation_started"]==2 and counts["evaluation_completed"]==1,counts
    assert counts["evaluation_reclaimed"]==1 and counts["consumer_read_result"]==2,counts
    with closing(sqlite3.connect(directory/"executor.sqlite")) as connection:
        assert connection.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]==1
        stored=json.loads(connection.execute("SELECT result_json FROM executions WHERE status='SUCCEEDED'").fetchone()[0])
    assert read(directory/"result.json")==stored==read(directory/"workflow-result.json")
    summary={"accepted_jobs":1,"evaluation_attempts":2,"evaluation_completed":1,
             "consumer_reads":2,"workflow_result_matches_executor":True,"api_requests":0}
    (directory/"verification.json").write_text(json.dumps(summary,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(summary,indent=2))


if __name__=="__main__":
    main()
