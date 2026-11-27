"""Pipeline: model call -> calibrate -> validate -> write (or fail cleanly).

Rule from the problem statement: when the model call fails, or when fewer
than 2 chapters remain after calibration, write NOTHING to
ip_output_versions and mark the step failed. No partial chapters are ever
produced.
"""
from __future__ import annotations

from src.calibrate import (
    MIN_CHAPTERS,
    calibrate_chapters,
    format_timeline,
    validate_coverage,
)
from src.store import count_chapters, open_store, write_chapters


def run_pipeline(model_fn, segments, duration, prompt_version, db_path):
    """Run one program end to end. model_fn takes no args and returns chapters.

    Returns a dict with ok / step_failed / wrote. On failure the store is
    left untouched (wrote is False and no row is added).
    """
    try:
        raw = model_fn()
    except Exception as exc:  # noqa: BLE001 - model failure is a defined path
        return {
            "ok": False,
            "step_failed": True,
            "wrote": False,
            "error": "model call failed: %s" % exc,
        }
    calibrated = calibrate_chapters(raw, segments, duration)
    if len(calibrated) < MIN_CHAPTERS:
        return {
            "ok": False,
            "step_failed": True,
            "wrote": False,
            "error": "fewer than 2 chapters after calibration: %d" % len(calibrated),
        }
    errors = validate_coverage(calibrated, duration)
    if errors:
        return {
            "ok": False,
            "step_failed": True,
            "wrote": False,
            "error": "; ".join(errors),
        }
    timeline = format_timeline(calibrated, duration)
    conn = open_store(db_path)
    try:
        row_id = write_chapters(conn, calibrated, timeline, prompt_version)
    finally:
        conn.close()
    return {
        "ok": True,
        "step_failed": False,
        "wrote": True,
        "row_id": row_id,
        "chapters": calibrated,
        "timeline": timeline,
    }


__all__ = ["count_chapters", "run_pipeline"]
