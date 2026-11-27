"""Load #2301 sample cases (fictional data only)."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_cases():
    cases = []
    with open(ROOT / "data" / "cases.jsonl", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                cases.append(json.loads(line))
    return cases


def case_by_id(case_id):
    for case in load_cases():
        if case["id"] == case_id:
            return case
    raise KeyError(case_id)


def load_segments():
    with open(ROOT / "data" / "segments.json", encoding="utf-8") as fh:
        return json.load(fh)


def check_cases(cases):
    """Calibrate every case and collect coverage errors (empty means pass)."""
    from src.calibrate import calibrate_chapters, validate_coverage

    errors = []
    for case in cases:
        calibrated = calibrate_chapters(
            case["chapters"], case["segments"], case["duration"]
        )
        for error in validate_coverage(calibrated, case["duration"]):
            errors.append("%s: %s" % (case["id"], error))
    return errors
