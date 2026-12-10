"""Versioned, content-addressed evidence for cross-pipeline investigations."""
import hashlib
import json

from evaltrace.batch import compare_runs, compare_case, index_cases
from evaltrace.context import METRIC, compare_context, compare_rerank


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def evidence(kind, payload):
    return {"id": digest({"kind": kind, "payload": payload}), "kind": kind, "payload": payload}


def bundle(adapter, baseline, candidate, repaired, before, after, component, provenance):
    records = [
        evidence("change", {"component": component, "before": before, "after": after}),
        evidence("replay", {"baseline_digest": digest(baseline), "candidate_digest": digest(candidate),
                            "repaired": repaired, "settings": before}),
    ]
    document = {"protocol_version": "1.0", "adapter": adapter,
            "baseline": baseline, "candidate": candidate,
            "allowed_changes": [component], "provenance": provenance, "evidence": records}
    return json.loads(json.dumps(document, ensure_ascii=False))


def validate(document):
    if not isinstance(document, dict):
        raise ValueError("Evidence bundle must be an object")
    if document.get("protocol_version") not in {"1.0", "1.1", "1.2"}:
        raise ValueError("Unsupported evidence protocol")
    if document["protocol_version"] in {"1.1", "1.2"} and document.get("metric") != METRIC:
        raise ValueError("Context protocols require an explicit context coverage metric")
    for field in ("adapter", "provenance"):
        if not isinstance(document.get(field), dict) or not document[field]:
            raise ValueError("Bundle requires adapter and producer provenance")
    if not isinstance(document.get("evidence"), list):
        raise ValueError("Bundle requires evidence records")
    ids = set()
    for record in document["evidence"]:
        if not isinstance(record, dict) or not isinstance(record.get("kind"), str) or not isinstance(record.get("payload"), dict):
            raise ValueError("Malformed evidence record")
        if set(record) != {"id", "kind", "payload"}:
            raise ValueError("Malformed evidence record")
        if record["id"] != digest({"kind": record["kind"], "payload": record["payload"]}):
            raise ValueError("Evidence content digest mismatch")
        if record["id"] in ids:
            raise ValueError("Duplicate evidence identity")
        ids.add(record["id"])
    allowed = document.get("allowed_changes", [])
    if not isinstance(allowed, list) or any(item not in {"config", "code", "model", "index"} for item in allowed):
        raise ValueError("Unsupported declared change")
    comparison = compare_runs(document["baseline"], document["candidate"], allowed_changes=allowed)
    return comparison


def diagnose(document):
    comparison = validate(document)
    output = []
    if not comparison["comparable"]:
        return {"protocol_version": document["protocol_version"], "metric": document.get("metric", "hit_at_1"), "adapter": document["adapter"],
                "comparable": False, "differences": comparison["differences"], "claims": []}
    baseline, candidate = document["baseline"], document["candidate"]
    left, right = index_cases(baseline), index_cases(candidate)
    records = {item["kind"]: item for item in document["evidence"]}
    # Ambiguous duplicate kinds are rejected rather than silently selecting a record.
    if len(records) != len(document["evidence"]):
        raise ValueError("Ambiguous evidence kinds")
    for case_id in sorted(left.keys() | right.keys()):
        if document["protocol_version"] in {"1.1", "1.2"}:
            finding = compare_context(case_id, baseline, candidate, left.get(case_id), right.get(case_id))
            if document["protocol_version"] == "1.2":
                rank_record = records.get("rerank_boundary")
                rank_linked = rank_record and rank_record["payload"] == {
                    "baseline_digest": digest(baseline), "candidate_digest": digest(candidate)}
                finding = compare_rerank(case_id, baseline, candidate, left.get(case_id), right.get(case_id), rank_linked)
            context_record = records.get("generation_context")
            linked = context_record and context_record["payload"] == {
                "baseline_digest": digest(baseline), "candidate_digest": digest(candidate)}
            if not linked:
                finding = {"case_id": case_id, "verdict": "insufficient_evidence", "stage": None,
                           "reason": "generation_context_record_missing_or_unlinked"}
        else:
            finding = compare_case(case_id, left.get(case_id), right.get(case_id))
        claim = {**finding, "cause": None, "evidence_ids": [],
                 "confidence": {"level": "insufficient", "basis": "trace requirements not satisfied",
                                "probability": None}, "claim_source": "deterministic_evidence_checks"}
        if finding["verdict"] != "insufficient_evidence":
            claim["confidence"] = {
                "level": "stage_supported" if finding.get("stage") else "outcome_supported",
                "basis": "observed exact chunk coverage at offline generation input" if document["protocol_version"] != "1.0" else "document Hit@1 and ordered chunk constraints",
                "probability": None}
            if document["protocol_version"] in {"1.1", "1.2"}:
                claim["evidence_ids"] = [context_record["id"]]
                if document["protocol_version"] == "1.2" and finding.get("stage"):
                    claim["evidence_ids"].append(rank_record["id"])
        if document["protocol_version"] == "1.0" and finding["verdict"] == "regression" and {"change", "replay"}.issubset(records):
            change, replay = records["change"]["payload"], records["replay"]["payload"]
            component = change.get("component")
            before, after = change.get("before", {}), change.get("after", {})
            differing = {key for key in before.keys() | after.keys() if before.get(key) != after.get(key)}
            repaired = replay.get("repaired", {})
            linked = (replay.get("baseline_digest") == digest(baseline)
                      and replay.get("candidate_digest") == digest(candidate))
            settings_match = (replay.get("settings") == before
                              and before == baseline["pipeline"] and after == candidate["pipeline"])
            repair_comparison = compare_runs(baseline, repaired) if repaired else None
            repaired_case = index_cases(repaired).get(case_id) if repaired else None
            restored = (repair_comparison and repair_comparison["comparable"]
                        and repaired_case == left.get(case_id))
            if linked and settings_match and differing == {component} and component in document["allowed_changes"] and restored:
                claim["cause"] = component + "_change"
                claim["evidence_ids"] = [records[kind]["id"] for kind in ("change", "replay")]
                claim["confidence"] = {
                    "level": "controlled_replay_supported",
                    "basis": "producer recorded one changed input and restoration reproduced the baseline",
                    "probability": None}
        output.append(claim)
    return {"protocol_version": document["protocol_version"], "metric": document.get("metric", "hit_at_1"), "adapter": document["adapter"],
            "comparable": True, "differences": comparison["differences"], "claims": output}


def markdown(report):
    execution = report.get("execution", {})
    lines = ["# EvalTrace 跨管线调查", "", "管线 " + report["adapter"]["name"], "",
             "指标 " + report.get("metric", "hit_at_1") + "。",
             "最终判断见 final_output，逐案来源见 prediction_sources。参考证据等级来自确定性校验。",
             "策略 " + report.get("strategy", "rule") + "，执行模式 " + execution.get("mode", "deterministic") + "。",
             "模型错误 " + str(execution.get("error")) + "。", "",
             "| 样本 | 结果 | 阶段 | 变更假设 | 判断来源 | 参考证据等级 |",
             "| --- | --- | --- | --- | --- | --- |"]
    final = {claim["case_id"]: claim for claim in report.get("final_output", {}).get("claims", [])}
    for reference in report["claims"]:
        case_id = reference["case_id"]
        claim = final.get(case_id, reference)
        source = report.get("prediction_sources", {}).get(case_id, "rule")
        if "final_output" in report and case_id not in final:
            claim = {"case_id": case_id, "verdict": "模型未完成", "stage": None, "cause": None}
            source = "model_failed"
        lines.append("| " + " | ".join(str(value) for value in (
            case_id, claim["verdict"], claim.get("stage") or "阶段未定",
            claim["cause"] or "待核验", source, reference["confidence"]["level"])) + " |")
    lines += ["", "证据等级表示当前证据满足的检查条件，probability=null。受控复验由适配器生产，来源与哈希见 JSON。"]
    return "\n".join(lines) + "\n"
