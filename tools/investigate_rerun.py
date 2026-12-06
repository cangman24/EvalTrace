"""Exercise a targeted rerun through Pydantic AI using an offline model driver."""
import argparse
import asyncio
import json
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel
from pydantic_ai import Agent, ModelRetry, RunContext
from pydantic_ai.messages import ModelResponse, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.usage import UsageLimits

from export_adaptive_rag import REVISION, capture, write_json


class Conclusion(BaseModel):
    hit_at_1_changed: bool


@dataclass
class Investigation:
    source: Path
    case_id: str
    reference: dict
    tools_called: list[str] = field(default_factory=list)
    rerun: dict | None = None


def offline_driver(messages, info: AgentInfo) -> ModelResponse:
    returns = {
        part.tool_name: part.content
        for message in messages
        for part in message.parts
        if isinstance(part, ToolReturnPart)
    }
    if "inspect_reference" not in returns:
        return ModelResponse(parts=[ToolCallPart("inspect_reference", {})])
    if "rerun_fixed_candidates" not in returns:
        return ModelResponse(parts=[ToolCallPart("rerun_fixed_candidates", {})])
    evidence = returns["rerun_fixed_candidates"]
    return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, {
        "hit_at_1_changed": hit_changed(evidence),
    })])


def hit_changed(rankings):
    return rankings["lexical"]["hit_at_1"] != rankings["passthrough"]["hit_at_1"]


agent = Agent(
    FunctionModel(offline_driver),
    deps_type=Investigation,
    output_type=Conclusion,
    instructions=(
        "Inspect the assigned reference case, run the fixed-candidate comparison, "
        "then report whether document-level Hit@1 changed. Use the rerun evidence."
    ),
)


@agent.tool
def inspect_reference(ctx: RunContext[Investigation]) -> dict:
    """Read the query, gold documents and baseline ranking for the assigned case."""
    deps = ctx.deps
    records = [
        case for case in deps.reference["cases"]
        if isinstance(case, dict) and case.get("case_id") == deps.case_id
    ]
    if len(records) != 1:
        raise ValueError(f"Expected one reference case with ID {deps.case_id}")
    deps.tools_called.append("inspect_reference")
    return {key: records[0].get(key) for key in ("case_id", "query", "gold_doc_ids", "post_rerank")}


@agent.tool
async def rerun_fixed_candidates(ctx: RunContext[Investigation]) -> dict:
    """Compare lexical reranking against passthrough on the verified candidate list."""
    deps = ctx.deps
    if "inspect_reference" not in deps.tools_called:
        raise ModelRetry("Inspect the reference case before requesting a rerun")
    if deps.rerun is None:
        deps.rerun = await capture(deps.source, case_id=deps.case_id, reference=deps.reference)
    deps.tools_called.append("rerun_fixed_candidates")
    return deps.rerun["rankings"]


@agent.output_validator
def verify_conclusion(ctx: RunContext[Investigation], output: Conclusion) -> Conclusion:
    """Require the final claim to agree with the observed rerun."""
    rerun = ctx.deps.rerun
    if rerun is None or output.hit_at_1_changed != hit_changed(rerun["rankings"]):
        raise ModelRetry("Use the completed rerun evidence to determine whether Hit@1 changed")
    return output


async def investigate(deps):
    result = await agent.run(
        f"Investigate the reranker effect on case {deps.case_id}.",
        deps=deps,
        usage_limits=UsageLimits(request_limit=4, tool_calls_limit=2),
    )
    return {
        "driver": "offline_function_model",
        "tools_called": deps.tools_called,
        "conclusion": result.output.model_dump(),
        "rerun": deps.rerun,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path, help=f"Adaptive-RAG at {REVISION}")
    parser.add_argument("--case-id", required=True)
    parser.add_argument("--reference-run", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()
    if args.report.resolve() == args.reference_run.resolve():
        parser.error("The report must not overwrite the reference run")
    try:
        reference = json.loads(args.reference_run.read_text(encoding="utf-8"))
        if (
            not isinstance(reference, dict)
            or reference.get("origin") != "observed"
            or not isinstance(reference.get("cases"), list)
        ):
            raise ValueError("Investigation requires an observed reference run with a cases list")
        report = asyncio.run(investigate(Investigation(args.source.resolve(), args.case_id, reference)))
        write_json(args.report, report)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
