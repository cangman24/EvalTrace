"""DBOS consumer and fault injector for the local read-only evaluator."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import time

from dbos import DBOS, SetWorkflowID
import complete_local_rerun as evaluator
from recovery_worker import event


def wait_for(path):
    deadline = time.monotonic()+35
    while not path.exists():
        if time.monotonic()>deadline:
            raise TimeoutError(f"Experiment gate was not released: {path.name}")
        time.sleep(0.05)


@DBOS.step()
def consume_result(directory):
    directory = Path(directory)
    with closing(sqlite3.connect(directory/"executor.sqlite")) as connection:
        row = connection.execute(
            "SELECT status,result_json FROM executions WHERE operation_id='r002-rerun-001'"
        ).fetchone()
    if row is None or row[0] != "SUCCEEDED":
        raise ValueError("A completed executor result is required")
    result = json.loads(row[1])
    receipt = json.loads((directory/"receipt.json").read_text(encoding="utf-8"))
    if any(result[field] != receipt["result"][field] for field in ("job_id","operation_id")):
        raise ValueError("Executor result does not match the accepted operation")
    event(directory,"consumer_read_result")
    wait_for(directory/"allow-consume")
    return result


@DBOS.workflow()
def consume_workflow(directory):
    return consume_result(directory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode",choices=["interrupt-execution","consume"],required=True)
    parser.add_argument("--directory",type=Path,required=True)
    parser.add_argument("--source",type=Path)
    args=parser.parse_args()
    directory=args.directory.resolve()
    if args.mode=="interrupt-execution":
        if args.source is None:
            parser.error("--source is required for execution")
        original=evaluator.capture
        async def held_capture(*positional,**keywords):
            result=await original(*positional,**keywords)
            event(directory,"capture_ready_before_commit")
            wait_for(directory/"allow-result")
            return result
        evaluator.capture=held_capture
        evaluator.run_job(directory,args.source.resolve(),
                          Path(__file__).resolve().parents[1]/"examples/diagnosis-smoke/baseline.json")
        return

    DBOS(config={
        "name":"evaltrace-result-consumer","application_version":"result-consumer-v1",
        "system_database_url":"sqlite:///"+(directory/"consumer.sqlite").as_posix(),
        "executor_id":"local","enable_otlp":False,
    })
    DBOS.launch()
    try:
        workflow_id="read-completed-r002"
        if DBOS.get_workflow_status(workflow_id) is None:
            with SetWorkflowID(workflow_id):
                handle=DBOS.start_workflow(consume_workflow,str(directory))
        else:
            handle=DBOS.retrieve_workflow(workflow_id)
        result=handle.get_result()
        (directory/"workflow-result.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    finally:
        DBOS.destroy()


if __name__=="__main__":
    main()
