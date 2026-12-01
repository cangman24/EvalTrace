"""Persist a full r002 m1_investigation from a verified pipeline-failure event."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import time

from dbos import DBOS, SetWorkflowID
from investigate_case import read, save, ROOT
from evaltrace.batch import compare_runs
from complete_local_rerun import run_job, source_fingerprint
from local_execution_lock import execution_lock
from recovery_worker import event
from submission_worker import submit_step, reconcile_step


def validate(bundle, source):
    notice = read(bundle / "event.json")
    if notice.get("case_id") != "r002" or notice.get("comparison_mode") != "lexical-ascending":
        raise ValueError("Expected the supported r002 ascending-sort change")
    if notice.get("regression") is not True:
        raise ValueError("A failed regression event is required")
    for name in ("baseline", "candidate"):
        digest = hashlib.sha256((bundle / (name + ".json")).read_bytes()).hexdigest()
        if notice.get(name + "_sha256") != digest:
            raise ValueError("Pipeline artifact digest mismatch")
    if notice["source_sha256"] != source_fingerprint(source):
        raise ValueError("Source identity changed")
    for field, variable in (("repository", "GITHUB_REPOSITORY"), ("run_id", "GITHUB_RUN_ID"), ("commit", "GITHUB_SHA")):
        if os.getenv(variable) and notice[field] != os.environ[variable]:
            raise ValueError("Pipeline event does not belong to this CI execution")
    return notice


@DBOS.step()
def m1_read_reports(directory):
    root = Path(directory)
    pair = [read(root / "inputs" / (name + ".json")) for name in ("baseline", "candidate")]
    event(root, "reports_read")
    return pair


@DBOS.step()
def m1_diagnose(pair, directory):
    report = compare_runs(*pair, allowed_changes=("reranker",))
    finding = next((item for item in report["findings"] if item["case_id"] == "r002"), None)
    if not report["comparable"] or not finding or finding["stage"] != "reranking":
        raise ValueError("Fixed-input reranking regression is required")
    event(directory, "diagnosis_completed")
    return finding


@DBOS.step()
def m1_execute(directory, source, operation_id, receipt):
    root = Path(directory)
    save(root / "job" / "receipt.json", receipt)
    result = run_job(root / "job", Path(source), root / "inputs/baseline.json", "lexical-ascending")
    event(root, "evaluation_result_observed")
    # The verifier controls this file to interrupt before this step is checkpointed.
    deadline = time.monotonic() + 40
    while (root / "pause").exists():
        if time.monotonic() > deadline:
            raise TimeoutError("Recovery probe was not released")
        time.sleep(0.05)
    return result


@DBOS.step()
def m1_check_result(finding, result, notice, directory):
    if result["case_id"] != finding["case_id"] or result["status"] != "SUCCEEDED":
        raise ValueError("Result does not match the m1_investigation")
    ranks = result["rerun"]["rankings"]
    reproduced = ranks["lexical"]["hit_at_1"] and not ranks["lexical-ascending"]["hit_at_1"]
    event(directory, "result_checked")
    return {
        "event": notice, "finding": finding, "execution": result,
        "verdict": "reproduced_under_tested_change" if reproduced else "not_reproduced_under_tested_change",
        "hypothesis": "ascending lexical scores replace descending scores",
        "api_requests": 0,
    }


@DBOS.workflow()
def m1_investigation(directory, source, operation_id, notice):
    pair = m1_read_reports(directory)
    finding = m1_diagnose(pair, directory)
    receipt = submit_step(str(Path(directory) / "job"), operation_id)
    if receipt["status"] == "UNCERTAIN":
        receipt = reconcile_step(str(Path(directory) / "job"), operation_id)
    if receipt["status"] != "SUCCESS":
        raise ValueError("Submission is not confirmed")
    result = m1_execute(directory, source, operation_id, receipt)
    return m1_check_result(finding, result, notice, directory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--directory", type=Path, required=True)
    args = parser.parse_args()
    bundle, source, root = args.bundle.resolve(), args.source.resolve(), args.directory.resolve()
    notice = validate(bundle, source)
    identity = hashlib.sha256(json.dumps(notice, sort_keys=True).encode()).hexdigest()
    root.mkdir(parents=True, exist_ok=True)
    control = root / "control"
    control.mkdir(exist_ok=True)
    with execution_lock(control):
        manifest = root / "manifest.json"
        if manifest.exists() and read(manifest) != {"investigation_id": identity}:
            raise ValueError("Investigation directory belongs to another event")
        save(manifest, {"investigation_id": identity})
        inputs = root / "inputs"
        inputs.mkdir(exist_ok=True)
        for name in ("baseline", "candidate"):
            snapshot = inputs / (name + ".json")
            content = (bundle / snapshot.name).read_bytes()
            if snapshot.exists() and snapshot.read_bytes() != content:
                raise ValueError("Saved m1_investigation snapshot was modified")
            snapshot.write_bytes(content)
        job = root / "job"
        job.mkdir(exist_ok=True)
        (job / "release").touch()
        DBOS(config={
            "name": "evaltrace-m1", "application_version": "m1-v1", "executor_id": "local",
            "system_database_url": "sqlite:///" + (root / "workflow.sqlite").as_posix(),
            "enable_otlp": False,
        })
        DBOS.launch()
        try:
            workflow_id = "investigate-" + identity
            if DBOS.get_workflow_status(workflow_id) is None:
                with SetWorkflowID(workflow_id):
                    handle = DBOS.start_workflow(m1_investigation, str(root), str(source), identity, notice)
            else:
                handle = DBOS.retrieve_workflow(workflow_id)
            result = handle.get_result()
            result["investigation_id"] = identity
            save(root / "investigation.json", result)
            (root / "report.md").write_text(
                "# r002 持久调查\n\n"
                + "调查 " + identity + "\n\n"
                + "事件 " + notice["event_id"] + "\n\n"
                + "阶段 " + result["finding"]["stage"] + "\n\n"
                + "结论 " + result["verdict"] + "\n\n"
                + "已在同批候选上实际比较 lexical 与 lexical-ascending。"
                + "本次为受控排序配置故障，证据见 m1_investigation.json。\n",
                encoding="utf-8")
            print(json.dumps({"investigation_id": identity, "verdict": result["verdict"], "api_requests": 0}))
        finally:
            DBOS.destroy()


if __name__ == "__main__":
    main()
