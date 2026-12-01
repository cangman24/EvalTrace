"""Score the frozen 36-case protocol and persist bounded live model costs."""
import argparse
import asyncio
import json
import os
from pathlib import Path
from statistics import median
from time import perf_counter

import httpx
from openai import AsyncOpenAI
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.deepseek import DeepSeekProvider

from m2_adapters import ROOT
from evaltrace.protocol import digest, diagnose
from evaltrace.investigator import investigate

FIELDS = ("verdict", "stage", "cause")


class BudgetExceeded(RuntimeError):
    pass


class Budget:
    def __init__(self, cap):
        self.cap = cap
        self.reserved_cny = 0.0
        self.actual_upper_cny = 0.0
        self.requests = []
        self.stopped = False

    async def before(self, request):
        body = json.loads(request.content)
        maximum = body.get("max_tokens", body.get("max_completion_tokens", 512))
        # Bytes plus allowance upper-bound input tokens. Factor 10 is a reserve,
        # not a quoted currency exchange rate. Peak/cache-miss rates are used.
        reserve = ((len(request.content) + 4096) * 0.30 + maximum * 1.20) / 1_000_000 * 10
        if self.actual_upper_cny + self.reserved_cny + reserve > self.cap:
            self.stopped = True
            raise BudgetExceeded("Next request exceeds remaining reserved budget")
        self.reserved_cny += reserve
        request.extensions["m3_reserve"] = reserve
        self.requests.append({"maximum_reserved_cny": reserve, "status": None})

    async def after(self, response):
        await response.aread()
        reserve = response.request.extensions["m3_reserve"]
        usage = response.json().get("usage", {}) if response.status_code == 200 else {}
        if usage:
            cost = (usage.get("prompt_tokens", 0) * 0.30
                    + usage.get("completion_tokens", 0) * 1.20) / 1_000_000 * 10
        else:
            cost = reserve
        self.reserved_cny -= reserve
        self.actual_upper_cny += cost
        self.requests[-1].update(status=response.status_code, usage=usage, upper_cost_cny=cost)


def exact(claim, expected):
    return claim is not None and all(claim.get(field) == expected[field] for field in FIELDS)


def summary(records, total, live):
    results = {}
    for strategy in ("rule", "single_prompt", "multi_step"):
        rows = [row for row in records if row["strategy"] == strategy]
        causal = [row for row in rows if row["prediction"] and row["prediction"].get("cause")]
        supported = sum(set(row["prediction"]["evidence_ids"]) == set(row["valid_evidence_ids"])
                        for row in causal)
        results[strategy] = {
            "correct": sum(row["correct"] for row in rows), "denominator": total,
            "completed": len(rows), "failed": sum(bool(row["error"]) for row in rows),
            "not_run": total-len(rows),
            "preflight_cases": sum(row.get("prediction_source") == "preflight" for row in rows),
            "model_cases": sum(row.get("prediction_source") == "model" for row in rows), "p50_ms": median([row["elapsed_ms"] for row in rows]) if rows else None,
            "model_requests": sum(row["execution"].get("model_requests", 0) for row in rows),
            "input_tokens": sum(row["execution"].get("input_tokens") or 0 for row in rows),
            "output_tokens": sum(row["execution"].get("output_tokens") or 0 for row in rows),
            "accepted_causal_claims": len(causal), "evidence_supported": supported,
        }
    return {"mode": "real_model" if live else "offline_integration",
            "dataset_type": "frozen synthetic controlled-change acceptance",
            "top3": None, "strategies": results}


async def evaluate(args):
    directory = args.directory.resolve()
    directory.mkdir(parents=True, exist_ok=False)
    manifest = json.loads((args.cases / "manifest.json").read_text(encoding="utf-8"))
    labels = json.loads((args.cases / "labels.json").read_text(encoding="utf-8"))
    protocol = json.loads((ROOT / "examples/m3/protocol.json").read_text(encoding="utf-8"))
    if digest(protocol) != manifest["protocol_digest"] or len(labels) != protocol["case_count"]:
        raise ValueError("Frozen protocol or case count changed")
    if digest(labels) != manifest["labels_digest"]:
        raise ValueError("Frozen labels changed")
    documents = []
    for item in manifest["cases"]:
        document = json.loads((args.cases / (item["case_id"] + ".json")).read_text(encoding="utf-8"))
        if digest(document) != item["bundle_digest"]:
            raise ValueError("Frozen case changed")
        documents.append((item["case_id"], document))
    budget = Budget(args.budget_cny)
    client = None
    model = None
    starting_balance = None
    if args.live:
        key = os.environ["DEEPSEEK_API_KEY"]
        async with httpx.AsyncClient(timeout=20) as balance_client:
            r = await balance_client.get("https://api.deepseek.com/user/balance",
                                         headers={"Authorization": "Bearer " + key})
            r.raise_for_status()
            starting_balance = sum(float(row["total_balance"]) for row in r.json()["balance_infos"]
                                   if row["currency"] == "CNY")
        client = httpx.AsyncClient(timeout=25, event_hooks={"request": [budget.before], "response": [budget.after]})
        sdk = AsyncOpenAI(api_key=key, base_url="https://api.deepseek.com", max_retries=0, http_client=client)
        model = OpenAIChatModel(args.model, provider=DeepSeekProvider(openai_client=sdk))
    records = []
    try:
        for case_id, document in documents:
            expected = labels[case_id]
            for strategy in ("rule", "single_prompt", "multi_step"):
                if args.live and budget.stopped and strategy != "rule":
                    continue
                start = perf_counter()
                report = await investigate(
                    document, strategy, model if args.live and strategy != "rule" else None,
                    model_settings={"max_tokens": 512, "extra_body": {"thinking": {"type": "disabled"}}})
                if strategy == "rule":
                    prediction = report["claims"][0]
                else:
                    accepted = report.get("final_output") or report.get("accepted_model_output")
                    prediction = accepted["claims"][0] if accepted and accepted["claims"] else None
                row = {"case_id": case_id, "strategy": strategy, "expected": expected,
                       "prediction": prediction, "correct": exact(prediction, expected),
                       "error": report["execution"].get("error"),
                       "valid_evidence_ids": report["claims"][0]["evidence_ids"],
                       "elapsed_ms": round((perf_counter() - start) * 1000),
                       "execution": report["execution"],
                       "prediction_source": report.get("prediction_sources", {}).get(case_id)}
                records.append(row)
                with (directory / "cases.jsonl").open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(row, ensure_ascii=False) + "\n")
            interim = summary(records, len(documents), args.live)
            interim.update({"protocol_digest": manifest["protocol_digest"],
                            "budget_upper_cny": budget.actual_upper_cny + budget.reserved_cny,
                            "budget_stopped": budget.stopped})
            (directory / "report.json").write_text(json.dumps(interim, indent=2) + "\n", encoding="utf-8")
            print(json.dumps({"case": case_id, "completed_rows": len(records),
                              "cost_upper_cny": interim["budget_upper_cny"]}), flush=True)
    finally:
        if client:
            await client.aclose()
    result = summary(records, len(documents), args.live)
    result["protocol_digest"] = manifest["protocol_digest"]
    if args.live:
        async with httpx.AsyncClient(timeout=20) as balance_client:
            r = await balance_client.get("https://api.deepseek.com/user/balance",
                                         headers={"Authorization": "Bearer " + os.environ["DEEPSEEK_API_KEY"]})
            r.raise_for_status()
            ending_balance = sum(float(row["total_balance"]) for row in r.json()["balance_infos"]
                                 if row["currency"] == "CNY")
        result["cost"] = {"budget_cny": args.budget_cny, "balance_decrease_cny": round(starting_balance-ending_balance, 6),
                          "conservative_upper_cny": budget.actual_upper_cny + budget.reserved_cny,
                          "budget_stopped": budget.stopped, "http_requests": len(budget.requests),
                          "pricing_source": "https://api-docs.deepseek.com/quick_start/pricing/",
                          "reserve_conversion_factor": 10, "requests": budget.requests}
    (directory / "report.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key:value for key,value in result.items() if key != "cost"},indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--budget-cny", type=float, default=0)
    parser.add_argument("--model", default="deepseek-flash")
    args = parser.parse_args()
    if args.live and not 0 < args.budget_cny <= 3:
        parser.error("This experiment is authorized for a maximum of CNY 3")
    asyncio.run(evaluate(args))


if __name__ == "__main__":
    main()
