"""Verify r002 report recovery after an injected post-evaluation write failure."""
import argparse
from pathlib import Path
from unittest.mock import patch

import investigate_case as app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    args = parser.parse_args()
    directory = args.directory.resolve()
    if directory.exists():
        parser.error("Use a new directory to preserve previous evidence")
    source = args.source.resolve()
    baseline = app.ROOT / "examples/diagnosis-smoke/baseline.json"
    candidate = app.ROOT / "examples/diagnosis-smoke/candidate.json"
    original = app.save

    def fail_report(path, value):
        if path.name == "investigation.json":
            raise OSError("injected final-report write failure")
        return original(path, value)

    try:
        with patch.object(app, "save", side_effect=fail_report):
            app.investigate(directory, source, baseline, candidate)
    except OSError as error:
        if str(error) != "injected final-report write failure":
            raise
    else:
        raise AssertionError("The fault injection did not reach final report generation")
    if (directory / "investigation.json").exists():
        raise AssertionError("Final report unexpectedly exists before recovery")
    recovered = app.investigate(directory, source, baseline, candidate)
    replay = app.investigate(directory, source, baseline, candidate)
    if recovered != replay:
        raise AssertionError("Completed investigation changed during replay")
    expected = dict(accepted_jobs=1, evaluation_attempts=1, evaluation_completed=1, api_requests=0)
    if replay["verification"] != expected:
        raise AssertionError(f"Unexpected execution counts: {replay['verification']}")
    if replay["conclusion"]["verdict"] != "not_reproduced_under_tested_change":
        raise AssertionError("The real rerun must not inherit the injected ranking failure")
    summary = {
        "interruption": "injected_report_write_error_after_persisted_evaluation",
        "resumed_report_matches_replay": True,
        **expected,
    }
    app.save(directory / "resume-verification.json", summary)
    print((directory / "resume-verification.json").read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
