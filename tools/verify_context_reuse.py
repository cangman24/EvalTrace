"""Reuse context protocol on the known p06 upstream-ranking failure."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from capture_generation_context import capture, make_bundle, save
from evaltrace.protocol import diagnose, markdown

VERSIONS = {"failed": "2e97fee", "repaired": "ae06edb"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--worker", choices=VERSIONS)
    parser.add_argument("--include-rerank", action="store_true", help="Produce protocol 1.2 with bound rerank inputs")
    args = parser.parse_args()
    if args.worker:
        revision = subprocess.check_output(["git", "-C", str(args.source), "rev-parse",
                                            VERSIONS[args.worker] + "^{commit}"], text=True).strip()
        save(args.directory, capture(args.source.resolve(), revision, args.worker, case_id="p06", include_rerank=args.include_rerank))
        return
    if args.directory.exists():
        parser.error("Use a new directory")
    args.directory.mkdir(parents=True)
    packets = {}
    for label in VERSIONS:
        path = args.directory.resolve() / (label + ".json")
        command = [sys.executable, "-X", "utf8", "-B", str(Path(__file__).resolve()),
                   "--source", str(args.source.resolve()), "--directory", str(path), "--worker", label]
        if args.include_rerank:
            command.append("--include-rerank")
        subprocess.run(command, check=True, timeout=90)
        packets[label] = json.loads(path.read_text(encoding="utf-8"))
    if packets["failed"]["run"]["cases"][0]["trace_id"] == packets["repaired"]["run"]["cases"][0]["trace_id"]:
        raise ValueError("Expected independent requests")
    for name, before, after in (("recovery", "failed", "repaired"),
                                ("healthy-reference", "repaired", "failed")):
        document = make_bundle(packets[before]["run"], packets[after]["run"],
                               protocol_version="1.2" if args.include_rerank else "1.1")
        document["provenance"]["scope"] = "Known p06 development case; healthy-reference reverses chronology, not a new PR regression"
        report = diagnose(document)
        save(args.directory / (name + "-bundle.json"), document)
        save(args.directory / (name + "-report.json"), report)
        (args.directory / (name + ".md")).write_text(markdown(report), encoding="utf-8")
        print(json.dumps(report["claims"], ensure_ascii=False))


if __name__ == "__main__":
    main()
