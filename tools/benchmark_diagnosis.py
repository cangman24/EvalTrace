"""Score three diagnosis strategies on independently labeled retrieval cases."""
import argparse
import asyncio
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from time import perf_counter
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel
from pydantic_ai import Agent, ModelRetry, RunContext
from pydantic_ai.exceptions import AgentRunError, ModelHTTPError
from pydantic_ai.messages import ModelResponse, ToolCallPart, ToolReturnPart, UserPromptPart
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.usage import RunUsage, UsageLimits

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evaltrace.batch import compare_case, compare_runs, index_cases

Diagnosis = Literal["retrieval", "reranking", "no_regression", "insufficient_evidence", "unresolved"]


class Answer(BaseModel):
    diagnosis: Diagnosis


def rule(case_id, trace):
    result = compare_case(case_id, trace["baseline"], trace["candidate"])
    if result["verdict"] == "insufficient_evidence":
        return "insufficient_evidence"
    if result["verdict"] != "regression":
        return "no_regression"
    return result["stage"] or "unresolved"


def evidence_view(trace):
    # Keep execution and injection labels outside of prompts and tool results.
    fields = ("query", "gold_doc_ids", "pre_rerank", "post_rerank", "pre_rerank_chunks")
    return {key: trace[key] for key in fields if key in trace} if trace is not None else None


@dataclass
class Evidence:
    trace: dict
    calls: list[str] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)


INSTRUCTIONS = (
    "Diagnose a document-level Hit@1 regression. If the previous top document was not gold "
    "or the new top document is gold, classify no_regression after checking evidence. "
    "If all gold documents are absent from the new reranker input, classify retrieval. "
    "Classify reranking only if both ordered chunk lists and their document mappings match. "
    "Use insufficient_evidence for missing or inconsistent evidence and unresolved for a "
    "regression whose stage cannot be assigned. Use only the supplied evidence."
)
single = Agent(deps_type=Evidence, output_type=Answer, instructions=INSTRUCTIONS)
multi = Agent(
    deps_type=Evidence,
    output_type=Answer,
    instructions=INSTRUCTIONS + " Read both tools before giving a final answer.",
)


@multi.tool
def read_rankings(ctx: RunContext[Evidence]) -> dict:
    """Return both queries, gold documents and final rankings."""
    ctx.deps.calls.append("read_rankings")
    return {
        side: {key: case[key] for key in ("query", "gold_doc_ids", "post_rerank") if key in case}
        if case is not None else None
        for side, case in ctx.deps.trace.items()
    }


@multi.tool
def read_candidates(ctx: RunContext[Evidence]) -> dict:
    """Return both ordered reranker inputs, at document and chunk level."""
    ctx.deps.calls.append("read_candidates")
    return {
        side: {key: case[key] for key in ("pre_rerank", "pre_rerank_chunks") if key in case}
        if case is not None else None
        for side, case in ctx.deps.trace.items()
    }


@multi.output_validator
def require_both_tools(ctx: RunContext[Evidence], output: Answer) -> Answer:
    if not {"read_rankings", "read_candidates"}.issubset(ctx.deps.calls):
        raise ModelRetry("Read both evidence tools before concluding the investigation")
    return output


@single.output_validator
@multi.output_validator
def validate_conclusion(ctx: RunContext[Evidence], output: Answer) -> Answer:
    trace = ctx.deps.trace
    observed = compare_case("validation", trace["baseline"], trace["candidate"])
    diagnosis = output.diagnosis
    reason = None
    if diagnosis in {"retrieval", "reranking"} and observed.get("stage") != diagnosis:
        reason = (
            "A stage claim needs supporting evidence. Retrieval requires all gold documents "
            "to be absent from the candidate input; reranking requires identical ordered inputs."
        )
    elif diagnosis == "no_regression" and observed["verdict"] == "regression":
        reason = "Hit@1 changed from a gold first result to a nongold first result."
    elif diagnosis == "insufficient_evidence" and observed["verdict"] != "insufficient_evidence":
        reason = "The required trace fields are present and consistent."
    if reason:
        ctx.deps.rejected.append({"diagnosis": diagnosis, "reason": reason})
        raise ModelRetry(reason + " Review the evidence and use unresolved when stage attribution is unsupported.")
    return output


def offline_model(messages, info):
    """Exercise transport and scoring with the deterministic rule as the test driver."""
    parts = [part for message in messages for part in message.parts]
    prompt = next(part.content for part in parts if isinstance(part, UserPromptPart))
    request = json.loads(prompt)
    if info.function_tools:
        returns = {part.tool_name: part.content for part in parts if isinstance(part, ToolReturnPart)}
        for name in ("read_rankings", "read_candidates"):
            if name not in returns:
                return ModelResponse(parts=[ToolCallPart(name, {})])
        trace = {
            side: {**returns["read_rankings"][side], **returns["read_candidates"][side]}
            if returns["read_rankings"][side] is not None else None
            for side in ("baseline", "candidate")
        }
    else:
        trace = request["evidence"]
    return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, {
        "diagnosis": rule(request["case_id"], trace),
    })])


async def run_model(model, strategy, case_id, trace, offline, *, local=False):
    deps = Evidence(trace)
    is_multi = strategy == "multi_step"
    target = multi if is_multi else single
    prompt = {"case_id": case_id}
    if not is_multi:
        prompt["evidence"] = trace
    usage = RunUsage()
    http_status = None
    try:
        result = await target.run(
            json.dumps(prompt, ensure_ascii=False), model=model, deps=deps,
            usage_limits=UsageLimits(request_limit=5 if is_multi else 2, tool_calls_limit=4),
            usage=usage,
            model_settings={"temperature": 0, "max_tokens": 256} if local else None,
        )
        prediction = result.output.diagnosis
        error = None
    except AgentRunError as exc:
        if offline:
            raise
        prediction = None
        error = type(exc).__name__
        if isinstance(exc, ModelHTTPError):
            http_status = exc.status_code

    return {
        "prediction": prediction,
        "rejected_conclusions": deps.rejected,
        "error": error,
        "http_status": http_status,
        "tool_calls": deps.calls,
        "model_requests": usage.requests,
        "input_tokens": None if offline else usage.input_tokens,
        "output_tokens": None if offline else usage.output_tokens,
    }


def local_model(model_name, base_url):
    endpoint = urlsplit(base_url)
    if (
        endpoint.scheme not in {"http", "https"}
        or endpoint.hostname not in {"127.0.0.1", "localhost", "::1"}
        or endpoint.username or endpoint.password or endpoint.query or endpoint.fragment
        or endpoint.path.rstrip("/") != "/v1"
    ):
        raise ValueError("--base-url must be a loopback URL ending in /v1")
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.providers.openai import OpenAIProvider

    return OpenAIChatModel(
        model_name,
        provider=OpenAIProvider(base_url=base_url, api_key="local-evaltrace"),
    )


async def evaluate(baseline, candidate, labels, model_name=None, *, base_url=None):
    if not compare_runs(baseline, candidate)["comparable"]:
        raise ValueError("The two runs must be comparable before benchmarking")
    if not isinstance(labels, dict) or not labels:
        raise ValueError("Labels must be a nonempty mapping of case IDs to diagnoses")
    left, right = index_cases(baseline), index_cases(candidate)
    valid_labels = set(Diagnosis.__args__)
    model = local_model(model_name, base_url) if base_url else model_name
    if model is None:
        model = FunctionModel(offline_model)
    cases = []
    for case_id, expected in labels.items():
        if case_id not in left or case_id not in right or not isinstance(expected, str) or expected not in valid_labels:
            raise ValueError(f"Invalid label or missing case: {case_id}")
        trace = {"baseline": evidence_view(left[case_id]), "candidate": evidence_view(right[case_id])}
        prediction = rule(case_id, trace)
        strategies = {"fixed_rule": {"prediction": prediction, "model_requests": 0, "tool_calls": []}}
        for name in ("single_prompt", "multi_step"):
            if prediction in {"insufficient_evidence", "no_regression"}:
                strategies[name] = {
                    "prediction": prediction,
                    "skipped": (
                        "evidence_preflight" if prediction == "insufficient_evidence"
                        else "no_hit_at_1_regression"
                    ),
                    "model_requests": 0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "tool_calls": [],
                }
                continue
            started = perf_counter()
            strategies[name] = await run_model(
                model, name, case_id, trace, not model_name, local=base_url is not None
            )
            strategies[name]["elapsed_ms"] = round((perf_counter() - started) * 1000)
        cases.append({"case_id": case_id, "expected": expected, "strategies": strategies})

    return {
        "mode": "local_model" if base_url else ("configured_model" if model_name else "offline_integration_smoke"),
        "model": model_name,
        "case_count": len(cases),
        "conclusion_validation": "trace_constraints_with_one_correction",
        "correct": {
            name: sum(case["strategies"][name]["prediction"] == case["expected"] for case in cases)
            for name in ("fixed_rule", "single_prompt", "multi_step")
        },
        "failed": {
            name: sum(case["strategies"][name].get("error") is not None for case in cases)
            for name in ("single_prompt", "multi_step")
        },
        "by_diagnosis": {
            diagnosis: {
                "count": sum(case["expected"] == diagnosis for case in cases),
                "correct": {
                    strategy: sum(
                        case["expected"] == diagnosis
                        and case["strategies"][strategy]["prediction"] == diagnosis
                        for case in cases
                    )
                    for strategy in ("fixed_rule", "single_prompt", "multi_step")
                },
            }
            for diagnosis in sorted(set(labels.values()))
        },
        "model_strategy_decisions": {
            strategy: {
                "preflight": sum("skipped" in case["strategies"][strategy] for case in cases),
                "sent_to_model": sum("skipped" not in case["strategies"][strategy] for case in cases),
            }
            for strategy in ("single_prompt", "multi_step")
        },
        "cases": cases,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("baseline", "candidate", "labels", "report"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--model", help="Pydantic AI model ID. Omit for the offline integration smoke test")
    parser.add_argument("--base-url", help="Loopback OpenAI-compatible endpoint ending in /v1")
    args = parser.parse_args()
    if args.base_url and not args.model:
        parser.error("--base-url requires --model")
    if args.model and args.model.split(":", 1)[0] in {"test", "function"}:
        parser.error("Omit --model to use the labeled offline driver")
    inputs = (args.baseline, args.candidate, args.labels)
    if args.report.resolve() in {path.resolve() for path in inputs}:
        parser.error("Report path must differ from all input paths")
    try:
        baseline, candidate, labels = (
            json.loads(path.read_text(encoding="utf-8")) for path in inputs
        )
        report = asyncio.run(evaluate(baseline, candidate, labels, args.model, base_url=args.base_url))
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps({key: value for key, value in report.items() if key != "cases"}, indent=2))


if __name__ == "__main__":
    main()
