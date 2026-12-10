"""Run evidence-constrained Pydantic AI investigation over the shared bundle protocol."""
from dataclasses import dataclass, field
import json
from time import perf_counter
from typing import Literal

from pydantic import BaseModel, ConfigDict
from pydantic_ai import Agent, ModelRetry, RunContext
from pydantic_ai.messages import ToolCallPart, ToolReturnPart, UserPromptPart, ModelResponse
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.usage import RunUsage, UsageLimits

from evaltrace.protocol import diagnose


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: str
    verdict: Literal["regression", "improvement", "unchanged", "insufficient_evidence"]
    stage: Literal["retrieval", "reranking", "context_assembly"] | None
    cause: Literal["config_change", "code_change", "model_change", "index_change"] | None
    evidence_ids: list[str]


class Answer(BaseModel):
    claims: list[Claim]


@dataclass
class Investigation:
    document: dict
    calls: list[str] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)
    target_case_ids: list[str] | None = None


FIELDS = ("case_id", "verdict", "stage", "cause", "evidence_ids")


def supported_claims(document, case_ids=None):
    return [{key: claim.get(key) for key in FIELDS} for claim in diagnose(document)["claims"]
            if case_ids is None or claim["case_id"] in case_ids]


def make_agent(multi):
    target = Agent(
        deps_type=Investigation, output_type=Answer, retries=1,
        instructions=(
            "Return claims only for the case_ids assigned in the request. "
            "Use the declared metric: protocol 1.0 is document Hit@1; protocol 1.1 is exact chunk coverage at offline generation input. Use only the exact enum values declared by the output schema. "
            "Read ordered chunk inputs to support a retrieval or reranking stage. "
            "A context_assembly stage requires a linked generation_context record, its evidence ID, and gold chunks present after reranking but absent at the observed generation input. It does not establish an original root cause. "
            "Protocol 1.2 additionally needs linked rerank_boundary evidence for any stage; reranking means observed input-to-output loss, not an algorithm defect. Cite both context and rerank records. "
            "A cause named for the actual component (config_change, code_change, model_change or index_change) requires linked baseline/candidate replay digests, a single "
            "changed pipeline component, matching before/after pipeline settings and a restored "
            "run matching baseline. Cite both change and replay evidence IDs for such a cause. "
            "You may abstain from a cause with cause=null and empty evidence_ids. Return cause=null if checks cannot support it. Do not use a probability. "
            + ("Read all three evidence tools before concluding." if multi else "")
        ),
    )
    if multi:
        @target.tool
        def read_trace(ctx: RunContext[Investigation]) -> dict:
            """Read the two observed traces and protocol metadata."""
            ctx.deps.calls.append("read_trace")
            return {key: value for key, value in ctx.deps.document.items() if key != "evidence"} | {
                "context_records": [item for item in ctx.deps.document["evidence"] if item["kind"] in {"generation_context", "rerank_boundary"}]}

        @target.tool
        def read_changes(ctx: RunContext[Investigation]) -> list[dict]:
            """Read versioned component manifests before and after the pipeline change."""
            ctx.deps.calls.append("read_changes")
            return [item for item in ctx.deps.document["evidence"] if item["kind"] == "change"]

        @target.tool
        def read_replay(ctx: RunContext[Investigation]) -> list[dict]:
            """Read producer-recorded restoration runs and input identities."""
            ctx.deps.calls.append("read_replay")
            return [item for item in ctx.deps.document["evidence"] if item["kind"] == "replay"]

    @target.output_validator
    def validate_claims(ctx: RunContext[Investigation], output: Answer) -> Answer:
        expected = supported_claims(ctx.deps.document, ctx.deps.target_case_ids)
        actual = [claim.model_dump() for claim in output.claims]
        tools_complete = not multi or {"read_trace", "read_changes", "read_replay"}.issubset(ctx.deps.calls)
        expected_by_case = {claim["case_id"]: claim for claim in expected}
        supported = len(actual) == len(expected) and len({claim["case_id"] for claim in actual}) == len(actual)
        for claim in actual:
            reference = expected_by_case.get(claim["case_id"])
            if reference is None:
                supported = False
                continue
            supported = supported and claim["verdict"] == reference["verdict"]
            supported = supported and claim["stage"] in (None, reference["stage"])
            if claim["cause"] is None:
                if claim["stage"] == "context_assembly" or (ctx.deps.document["protocol_version"] == "1.2" and claim["stage"]):
                    supported = supported and bool(claim["evidence_ids"]) and set(claim["evidence_ids"]) == set(reference["evidence_ids"])
                elif ctx.deps.document["protocol_version"] in {"1.1", "1.2"}:
                    supported = supported and (not claim["evidence_ids"] or set(claim["evidence_ids"]) == set(reference["evidence_ids"]))
                else:
                    supported = supported and not claim["evidence_ids"]
            else:
                supported = supported and claim["cause"] == reference["cause"]
                supported = supported and set(claim["evidence_ids"]) == set(reference["evidence_ids"])
        if not tools_complete or not supported:
            ctx.deps.rejected.append({"claims": actual, "reason": "claim or evidence does not satisfy protocol"})
            raise ModelRetry("Check the ordered traces, linked replay and evidence IDs. "
                             "Return only conclusions supported by the evidence protocol.")
        return output

    return target


def offline_driver(messages, info):
    parts = [part for message in messages for part in message.parts]
    request = json.loads(next(part.content for part in parts if isinstance(part, UserPromptPart)))
    returns = {part.tool_name: part.content for part in parts if isinstance(part, ToolReturnPart)}
    if info.function_tools:
        for name in ("read_trace", "read_changes", "read_replay"):
            if name not in returns:
                return ModelResponse(parts=[ToolCallPart(name, {})])
        trace = dict(returns["read_trace"])
        context_records = trace.pop("context_records", [])
        document = {**trace, "evidence": returns["read_changes"] + returns["read_replay"] + context_records}
    else:
        document = request["document"]
    return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name,
                                            {"claims": supported_claims(document, request.get("case_ids"))})])


async def investigate(document, strategy="rule", model=None, *, model_settings=None):
    report = diagnose(document)
    report["strategy"] = strategy
    if strategy == "rule" or not report["comparable"]:
        report["final_output"] = {"claims": supported_claims(document)}
        report["prediction_sources"] = {claim["case_id"]: "rule" for claim in report["claims"]}
        report["execution"] = {"mode": "deterministic", "model_requests": 0, "api_requests": 0}
        return report

    preflight = [{key: claim.get(key) for key in FIELDS} for claim in report["claims"]
                 if claim["verdict"] != "regression"]
    target_ids = [claim["case_id"] for claim in report["claims"] if claim["verdict"] == "regression"]
    report["preflight_claims"] = preflight
    report["accepted_model_output"] = None
    report["prediction_sources"] = {claim["case_id"]: "preflight" for claim in preflight}
    if not target_ids:
        report["final_output"] = {"claims": preflight}
        report["execution"] = {
            "mode": "preflight", "skipped": "no_regression_or_insufficient_evidence",
            "model_requests": 0, "api_requests": 0, "input_tokens": 0, "output_tokens": 0,
            "tool_calls": [], "rejected_conclusions": [], "elapsed_ms": 0, "error": None}
        return report

    multi = strategy == "multi_step"
    deps = Investigation(document, target_case_ids=target_ids)
    target = make_agent(multi)
    usage = RunUsage()
    started = perf_counter()
    prompt = {"task": "Investigate only the assigned regression cases", "case_ids": target_ids}
    if not multi:
        prompt["document"] = document
    error = None
    accepted = None
    try:
        result = await target.run(
            json.dumps(prompt, ensure_ascii=False), deps=deps,
            model=model or FunctionModel(offline_driver), usage=usage,
            usage_limits=UsageLimits(request_limit=5 if multi else 2, tool_calls_limit=3),
            model_settings={"temperature": 0, "max_tokens": 1024, "timeout": 25, **(model_settings or {})},
        )
        accepted = result.output.model_dump()
    except Exception as exc:
        # Persist bounded failures without retaining provider response bodies or credentials.
        error = type(exc).__name__
    report["accepted_model_output"] = accepted
    final = {claim["case_id"]: claim for claim in preflight}
    for claim in accepted["claims"] if accepted else []:
        final[claim["case_id"]] = claim
        report["prediction_sources"][claim["case_id"]] = "model"
    report["final_output"] = {
        "claims": [final[claim["case_id"]] for claim in report["claims"] if claim["case_id"] in final]}
    report["execution"] = {
        "mode": "configured_model" if model else "offline_integration",
        "model_requests": usage.requests, "api_requests": usage.requests if model else 0,
        "input_tokens": usage.input_tokens if model else None,
        "output_tokens": usage.output_tokens if model else None,
        "tool_calls": deps.calls, "rejected_conclusions": deps.rejected,
        "elapsed_ms": round((perf_counter() - started) * 1000), "error": error,
    }
    return report
