"""Frozen offline contract for ClauseGuard's observed t006 hotel calculation."""
from unittest.mock import patch

from evaltrace.business import normalize_excerpt

CASE = {
    "id": "t006",
    "query": "去上海住了两晚，每晚600元，没有超标审批，可以报销多少？",
    "policy_path": "data/policies/travel",
    "threshold_route_enabled": False,
    "policy_version": "2026-12-v1",
    "answer": "按所给住宿金额测算：上海入住2晚，实际住宿总额1200元。标准为每人每晚500元，2晚合计上限1000元（HOT-001）。按已提供的超标审批情况，可申请1000元，自付200元（HOT-002）。这只是住宿额度计算，最终仍需核验有效票据和审核结果，不代表审批已通过或已支付。",
    "citations": [
        {"document_id": "travel_accommodation_8bc7694e", "title": "差旅住宿报销政策",
         "chunk_id": "travel_accommodation_8bc7694e_HOT-001_2026-12-v1_00",
         "section": "HOT-001 住宿标准", "clause_id": "HOT-001", "policy_version": "2026-12-v1"},
        {"document_id": "travel_accommodation_8bc7694e", "title": "差旅住宿报销政策",
         "chunk_id": "travel_accommodation_8bc7694e_HOT-002_2026-12-v1_00",
         "section": "HOT-002 超标住宿", "clause_id": "HOT-002", "policy_version": "2026-12-v1"},
    ],
}


def score(response, case):
    body = response.json()
    if not isinstance(body, dict):
        body = {}
    answer = body.get("answer")
    citations = body.get("citations")
    valid_answer = isinstance(answer, str) and normalize_excerpt(answer) == normalize_excerpt(case["answer"])
    valid_citations = isinstance(citations, list) and len(citations) == len(case["citations"]) and all(
        isinstance(citation, dict) for citation in citations
    )
    if valid_citations:
        projected = [{key: citation.get(key) for key in case["citations"][0]} for citation in citations]
        valid_citations = sorted(projected, key=lambda item: item["chunk_id"] or "") == sorted(
            case["citations"], key=lambda item: item["chunk_id"]
        )
    facts = {"complete_answer": valid_answer, "exact_citations": valid_citations,
             "no_proposal": body.get("pending_action") is None, "no_error": body.get("error_code") is None}
    return {
        "status": response.status_code, "answer": answer, "citations": citations,
        "refused": body.get("refused"), "strategy": body.get("strategy"), "facts": facts,
        "passed": response.status_code == 200 and body.get("refused") is False and all(facts.values()),
        "trace_id": getattr(response, "headers", {}).get("x-trace-id") or body.get("trace_id"),
    }


def evaluate(snapshot, cases, enabled, *, include_trace=False):
    from app.config.settings import Settings
    from app.main import create_app
    from fastapi.testclient import TestClient

    settings = Settings(
        _env_file=None, app_env="testing", assistant_domain="travel", log_level="WARNING",
        knowledge_dir=str(snapshot / "data/policies/travel"),
        database_url="sqlite+aiosqlite:///:memory:",
        deepseek_api_key="", embedding_api_key="", embedding_base_url="",
        travel_api_users={"evaltrace-ci": "evaltrace-offline-test-token"},
        redis_url="", qdrant_url="", mcp_enabled=False, mcp_remote_url="",
        local_embedding_enabled=False, local_embedding_force=False,
        cross_encoder_enabled=False, cross_encoder_force=False,
        unstructured_enabled=False, unstructured_force=False, threshold_route_enabled=enabled,
    )
    results = {}
    with patch("app.main.get_settings", return_value=settings), TestClient(create_app(settings)) as client:
        for case in cases:
            response = client.post("/api/v1/chat", json={"message": case["query"]},
                                   headers={"Authorization": "Bearer evaltrace-offline-test-token"})
            results[case["id"]] = score(response, case)
    return results
