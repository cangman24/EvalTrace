"""Prepare and score a counterbalanced investigation pilot using frozen M3 cases."""
import argparse
import csv
import json
from math import isfinite
from pathlib import Path
from statistics import median
import sys
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from evaltrace.protocol import diagnose, digest, markdown

PLAN = ROOT / "examples/investigation-benefit/plan.json"
FIELDS = ("verdict", "stage", "cause")
PARTICIPANTS = ("P1", "P2")
MATERIALS = ("baseline", "candidate", "change", "replay")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, document):
    path.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def assess(entry, expected):
    exact = all(entry[field] == expected[field] for field in FIELDS)
    supported = set(expected["materials"]).issubset(entry["references"])
    return {"exact_match": exact, "evidence_complete": supported, "passed": exact and supported}


def split_bundle(document):
    run_metadata = {key: value for key, value in document.items()
                    if key not in ("baseline", "candidate", "evidence")}
    records = {record["kind"]: record for record in document["evidence"]}
    return {
        "baseline": {**run_metadata, "run": document["baseline"]},
        "candidate": document["candidate"],
        "change": records.get("change"),
        "replay": records.get("replay"),
    }


def read_separate(directory):
    inputs = {name: load(directory / f"{name}.json") for name in MATERIALS}
    baseline = inputs["baseline"]
    return {**{key: value for key, value in baseline.items() if key != "run"},
            "baseline": baseline["run"], "candidate": inputs["candidate"],
            "evidence": [inputs[name] for name in ("change", "replay") if inputs[name] is not None]}


def trial_report(report, materials):
    sections = [markdown(report), "## 原始材料"]
    for name, data in materials.items():
        sections.append(
            f"<details>\n<summary>{name}</summary>\n\n"
            + "```json\n"
            + json.dumps(data, indent=2, ensure_ascii=False)
            + "\n```\n\n</details>"
        )
    return "\n\n".join(sections) + "\n"


def prepare(case_directory, output):
    plan = load(PLAN)
    manifest = load(case_directory / "manifest.json")
    labels = load(case_directory / "labels.json")
    protocol = load(ROOT / "examples/m3/protocol.json")
    if manifest["labels_digest"] != digest(labels) or manifest["protocol_digest"] != digest(protocol):
        raise ValueError("Frozen labels or scoring protocol changed")
    fingerprints = {item["case_id"]: item["bundle_digest"] for item in manifest["cases"]}
    selected = [item for pair in plan["pairs"] for item in pair]
    output.mkdir(parents=True, exist_ok=False)
    expected = {}
    check = {}
    forms = {participant: [] for participant in PARTICIPANTS}
    for index, source_id in enumerate(selected):
        trial = f"case-{index + 1:02d}"
        document = load(case_directory / f"{source_id}.json")
        if fingerprints[source_id] != digest(document):
            raise ValueError(f"Frozen bundle changed: {source_id}")
        label = labels[source_id]
        key = label.get("cause") or ("insufficient_evidence"
                if label["verdict"] == "insufficient_evidence" else "regression_without_cause")
        expected[trial] = {**label, "source_id": source_id,
                           "materials": plan["expected_materials"][key]}
        scratch = output / "benchmark-inputs" / trial
        scratch.mkdir(parents=True)
        packed = scratch / "bundle.json"
        save(packed, document)
        raw = scratch / "raw"
        raw.mkdir()
        materials = split_bundle(document)
        for name, data in materials.items():
            save(raw / f"{name}.json", data)
        elapsed = {"separate_files": [], "bundled_file": []}
        for repeat in range(6):
            paths = (("separate_files", lambda: read_separate(raw)),
                     ("bundled_file", lambda: load(packed)))
            for path, read in (paths if repeat % 2 == 0 else reversed(paths)):
                started = perf_counter_ns()
                report = diagnose(read())
                elapsed[path].append(perf_counter_ns() - started)
                claim = report["claims"][0]
                if any(claim.get(field) != label[field] for field in FIELDS):
                    raise ValueError(f"Machine check disagrees with the frozen label for {source_id}")
        check[trial] = {path: {"reads_per_trial": 4 if path == "separate_files" else 1,
                              "elapsed_ns": values} for path, values in elapsed.items()}

        for participant in PARTICIPANTS:
            method = "raw" if (index % 2 == 0) == (participant == "P1") else "evaltrace"
            case_path = output / participant / trial
            case_path.mkdir(parents=True)
            if method == "raw":
                for name, data in materials.items():
                    save(case_path / f"{name}.json", data)
            else:
                (case_path / "report.md").write_text(trial_report(report, materials), encoding="utf-8")
            forms[participant].append({"case": trial, "method": method, "elapsed_seconds": "",
                      "materials_opened": "", "verdict": "", "stage": "", "cause": "",
                      "references": "", "rationale": ""})
    for participant, rows in forms.items():
        first = "raw" if participant == "P1" else "evaltrace"
        rows.sort(key=lambda row: row["method"] != first)
        with (output / participant / "observations.csv").open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    save(output / "facilitator-key.json", expected)
    save(output / "machine-check.json", {
        "pilot": plan["id"], "frozen_protocol_digest": manifest["protocol_digest"],
        "selected_bundle_digests": {name: fingerprints[name] for name in selected},
        "case_count": len(selected), "human_participants": 0, "model_api_requests": 0,
        "measurement": "warm in-process file loading, JSON decoding and the same deterministic diagnosis",
        "repeats_per_case_per_path": 6, "correct_claims_each_path": len(selected),
        "reads_per_case": {"separate_files": 4, "bundled_file": 1},
        "median_ms": {name: round(median(item[name]["elapsed_ns"][i] for item in check.values()
                      for i in range(6)) / 1_000_000, 3) for name in ("separate_files", "bundled_file")},
        "samples": check,
    })
    print(output / "machine-check.json")


def score(directory):
    expected = load(directory / "facilitator-key.json")
    labels = load(PLAN)["labels"]
    groups = {"raw": [], "evaltrace": []}
    for participant in PARTICIPANTS:
        with (directory / participant / "observations.csv").open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        if len(rows) != len(expected) or {row["case"] for row in rows} != set(expected):
            raise ValueError(f"{participant}: submit exactly one row per case")
        for row in rows:
            index = int(row["case"].split("-")[1]) - 1
            method = "raw" if (index % 2 == 0) == (participant == "P1") else "evaltrace"
            if row["method"] != method or not row["elapsed_seconds"] or not row["materials_opened"]:
                raise ValueError(f"{participant} {row['case']}: missing measurement or changed assignment")
            entry = {field: row[field].strip() for field in FIELDS}
            entry = {field: value if value not in ("", "null") else None
                     for field, value in entry.items()}
            entry["references"] = [name.strip() for name in row["references"].split(",") if name.strip()]
            elapsed = float(row["elapsed_seconds"])
            views = int(row["materials_opened"])
            rationale = row["rationale"].strip()
            limit = len(MATERIALS) if method == "raw" else 1
            if not isfinite(elapsed) or elapsed <= 0 or not 1 <= views <= limit or not rationale:
                raise ValueError(f"{participant} {row['case']}: incomplete or invalid observation")
            if any(entry[field] not in labels[field] for field in FIELDS):
                raise ValueError(f"{participant} {row['case']}: unknown investigation label")
            if not entry["references"] or not set(entry["references"]).issubset(MATERIALS):
                raise ValueError(f"{participant} {row['case']}: missing or unknown material IDs")
            groups[method].append({"participant": participant, "case": row["case"],
                                  "elapsed_seconds": elapsed, "materials_opened": views,
                                  "rationale": rationale, **entry,
                                  **assess(entry, expected[row["case"]])})
    report = {method: {
        "trials": len(rows), "correct": sum(row["exact_match"] for row in rows),
        "correct_with_required_references": sum(row["passed"] for row in rows),
        "median_elapsed_seconds": median(row["elapsed_seconds"] for row in rows),
        "median_materials_opened": median(row["materials_opened"] for row in rows),
        "median_elapsed_seconds_on_passes": median(
            row["elapsed_seconds"] for row in rows if row["passed"]
        ) if any(row["passed"] for row in rows) else None,
        "rows": rows,
    } for method, rows in groups.items()}
    target = directory / "human-results.json"
    if target.exists():
        raise ValueError("Use a new output directory to preserve the previous scoring result")
    save(target, report)
    print(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    setup = commands.add_parser("prepare")
    setup.add_argument("--cases", type=Path, required=True)
    setup.add_argument("--output", type=Path, required=True)
    result = commands.add_parser("score")
    result.add_argument("--directory", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "prepare":
        prepare(args.cases, args.output.resolve())
    else:
        score(args.directory)


if __name__ == "__main__":
    main()
