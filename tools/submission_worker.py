"""Local simulation of an executor accepting a job before its receipt is lost."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import time

import actionlens as al
from actionlens.integrations.dbos import DBOSStepRunner, context_from_dbos_workflow
from dbos import DBOS, SetWorkflowID

from recovery_worker import event

WORKFLOW_ID = "submit-recovery"
OPERATION_ID = "r002-rerun-001"


def executor_lookup(directory, operation_id):
    with closing(sqlite3.connect(Path(directory) / "executor.sqlite")) as connection, connection:
        row = connection.execute(
            "SELECT job_id FROM jobs WHERE operation_id=?", (operation_id,)
        ).fetchone()
    return {"job_id": row[0], "operation_id": operation_id} if row else None


def configure_tool(directory, operation_id=OPERATION_ID):
    lens = al.ActionLens(project="evaltrace", storage_dir=Path(directory) / "governance")

    @lens.tool(name="submit_rerun", risk=al.RiskLevel.MUTATION,
               idempotency=al.IdempotencyPolicy.REQUIRED, lease_seconds=0.5)
    def submit(operation_id: str, idempotency_key: str):
        event(directory, "submit_body_entered")
        with closing(sqlite3.connect(Path(directory) / "executor.sqlite")) as connection, connection:
            connection.execute("CREATE TABLE IF NOT EXISTS jobs (operation_id TEXT PRIMARY KEY, job_id TEXT NOT NULL)")
            connection.execute("INSERT OR IGNORE INTO jobs VALUES (?, ?)", (operation_id, "job-r002" if operation_id == OPERATION_ID else "job-" + operation_id))
        event(directory, "executor_accepted")
        deadline = time.monotonic() + 40
        while not (Path(directory) / "release").exists():
            if time.monotonic() > deadline:
                raise TimeoutError("Experiment was not released")
            time.sleep(0.05)
        return executor_lookup(directory, operation_id)

    context = context_from_dbos_workflow(
        (WORKFLOW_ID if operation_id == OPERATION_ID else "investigate-" + operation_id), tool_name="submit_rerun", step_id="submit",
        project="evaltrace",
    )
    return lens, DBOSStepRunner(submit), context


@DBOS.step()
def submit_step(directory, operation_id=OPERATION_ID):
    lens, runner, context = configure_tool(directory, operation_id)
    try:
        result = runner.run(context, operation_id, idempotency_key=operation_id)
        event(directory, "submit_result_" + result.status)
        return result.model_dump(mode="json")
    finally:
        lens.close()


class ExecutorLookup:
    def __init__(self, directory):
        self.directory = directory

    def lookup(self, record):
        result = executor_lookup(self.directory, record.key)
        if result is None:
            return al.ProviderReconciliationObservation(
                state="UNKNOWN", summary="No independently confirmed acceptance record"
            )
        event(self.directory, "receipt_found")
        return al.ProviderReconciliationObservation(
            state="APPLIED",
            summary="The local executor has accepted the job; evaluation completion is separate",
            evidence_ref="executor-record/job-r002",
            result=result,
        )


@DBOS.step()
def reconcile_step(directory, operation_id=OPERATION_ID):
    lens, runner, context = configure_tool(directory, operation_id)
    try:
        resolution = lens.reconcile_uncertain(
            operation_id, al.ProviderStatusReconciler(ExecutorLookup(directory))
        )
        if resolution.outcome != "CONFIRMED_SUCCEEDED":
            raise RuntimeError("External acceptance remains unknown")
        result = runner.run(context, operation_id, idempotency_key=operation_id)
        if result.status != "SUCCESS":
            raise RuntimeError(f"Reconciled submission returned {result.status}")
        event(directory, "reconciled_success")
        return result.model_dump(mode="json")
    finally:
        lens.close()


@DBOS.workflow()
def submit_workflow(directory):
    result = submit_step(directory)
    if result["status"] == "UNCERTAIN":
        return reconcile_step(directory)
    if result["status"] != "SUCCESS":
        raise RuntimeError(f"Submission status requires review: {result['status']}")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    args = parser.parse_args()
    directory = args.directory.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    DBOS(config={
        "name": "evaltrace-submit-recovery",
        "system_database_url": "sqlite:///" + (directory / "workflow.sqlite").as_posix(),
        "application_version": "submit-recovery-v1",
        "executor_id": "local",
        "enable_otlp": False,
    })
    DBOS.launch()
    try:
        if DBOS.get_workflow_status(WORKFLOW_ID) is None:
            with SetWorkflowID(WORKFLOW_ID):
                handle = DBOS.start_workflow(submit_workflow, str(directory))
        else:
            handle = DBOS.retrieve_workflow(WORKFLOW_ID)
        result = handle.get_result()
        (directory / "receipt.json").write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
    finally:
        DBOS.destroy()


if __name__ == "__main__":
    main()
