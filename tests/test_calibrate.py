"""Tests for #2301 chapter boundary calibration (S5-IP-014).

AC1: 13 constructed abnormal cases (gap / overlap / short / out of bounds)
     all cover the full length with no overlap (pytest).
AC2: timeline format is correct on both sides of 59:59 and 1:00:00.
AC3: when the model call fails, ip_output_versions gets no chapter row.
"""
from __future__ import annotations

import copy

import pytest

from src.calibrate import (
    calibrate_chapters,
    convert_model_chapters,
    format_timeline,
    format_timestamp,
    validate_coverage,
)
from src.data import case_by_id, load_cases, load_segments
from src.pipeline import run_pipeline
from src.store import count_chapters, open_store, read_chapters

CASES = load_cases()
PROMPT_VERSION = "prompt-v0-sample"


def calibrated(case_id):
    case = case_by_id(case_id)
    return calibrate_chapters(case["chapters"], case["segments"], case["duration"])


# ---- AC1: every constructed case covers the full length, no overlap ----

@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_case_covers_full_length_without_overlap(case):
    result = calibrate_chapters(case["chapters"], case["segments"], case["duration"])
    assert validate_coverage(result, case["duration"]) == []
    assert result[0]["start"] == 0
    assert result[-1]["end"] == case["duration"]
    assert len(result) >= 2


def test_gap_01_merges_gap_into_previous_chapter():
    result = calibrated("gap-01")
    assert [(c["start"], c["end"]) for c in result] == [(0, 610), (610, 1200), (1200, 1800)]


def test_gap_02_last_chapter_is_extended_to_full_duration():
    result = calibrated("gap-02")
    assert result[-1]["end"] == 1800
    assert [(c["start"], c["end"]) for c in result] == [(0, 320), (320, 950), (950, 1800)]


def test_overlap_01_is_cut_at_next_chapter_start():
    result = calibrated("overlap-01")
    assert result[0]["end"] == 600
    assert [(c["start"], c["end"]) for c in result] == [(0, 600), (600, 1200), (1200, 1800)]


def test_overlap_02_chained_overlaps_resolve():
    result = calibrated("overlap-02")
    assert [(c["start"], c["end"]) for c in result] == [(0, 600), (600, 1200), (1200, 1800)]


def test_short_01_merges_into_shorter_neighbour():
    result = calibrated("short-01")
    assert len(result) == 2
    assert [(c["start"], c["end"]) for c in result] == [(0, 900), (900, 1800)]


def test_short_02_two_short_chapters_merge_to_exactly_120s():
    result = calibrated("short-02")
    assert len(result) == 3
    assert result[1]["end"] - result[1]["start"] == 120


def test_clamp_bounds():
    from src.calibrate import _clamp

    assert _clamp(-50, 1800) == 0
    assert _clamp(1900, 1800) == 1800
    assert _clamp(600, 1800) == 600


def test_oob_01_out_of_bounds_are_clamped():
    result = calibrated("oob-01")
    assert all(0 <= c["start"] < c["end"] <= 1800 for c in result)
    assert len(result) == 2


def test_first_01_first_chapter_is_forced_to_zero():
    result = calibrated("first-01")
    assert result[0]["start"] == 0
    assert [(c["start"], c["end"]) for c in result] == [(0, 900), (900, 1800)]


def test_snap_01_boundary_snaps_to_pause_at_least_0_8s():
    result = calibrated("snap-01")
    assert result[1]["start"] == 600


def test_snap_02_boundary_without_pause_stays_put():
    result = calibrated("snap-02")
    assert result[1]["start"] == 608


def test_mixed_01_gap_overlap_short_and_oob_together():
    result = calibrated("mixed-01")
    assert len(result) == 2
    assert [(c["start"], c["end"]) for c in result] == [(0, 700), (700, 1800)]


def test_edge_01_chapter_of_exactly_120s_stays():
    result = calibrated("edge-01")
    assert len(result) == 3
    assert result[1]["end"] - result[1]["start"] == 120


def test_edge_02_chapter_of_119s_merges():
    result = calibrated("edge-02")
    assert len(result) == 2
    assert [(c["start"], c["end"]) for c in result] == [(0, 900), (900, 1800)]


def test_calibrate_does_not_mutate_its_input():
    case = case_by_id("mixed-01")
    before = copy.deepcopy(case["chapters"])
    calibrate_chapters(case["chapters"], case["segments"], case["duration"])
    assert case["chapters"] == before


def test_validate_coverage_catches_a_gap():
    assert validate_coverage(
        [
            {"start": 0, "end": 600, "title": "a"},
            {"start": 610, "end": 1800, "title": "b"},
        ],
        1800,
    ) != []


def test_validate_coverage_catches_a_short_chapter():
    assert validate_coverage(
        [
            {"start": 0, "end": 900, "title": "a"},
            {"start": 900, "end": 960, "title": "b"},
            {"start": 960, "end": 1800, "title": "c"},
        ],
        1800,
    ) != []


# ---- AC2: timeline format on both sides of 59:59 / 1:00:00 ----

@pytest.mark.parametrize(
    "seconds,duration,expected",
    [
        (0, 1800, "00:00"),
        (59, 1800, "00:59"),
        (60, 1800, "01:00"),
        (3599, 3720, "0:59:59"),
        (3600, 3720, "1:00:00"),
        (3661, 3720, "1:01:01"),
        (3720, 3720, "1:02:00"),
        (59, 3600, "0:00:59"),
        (3600, 3601, "1:00:00"),
        # M5: a program of exactly 3600 s uses hh:mm:ss, never 60:00.
        (0, 3600, "0:00:00"),
        (3599, 3600, "0:59:59"),
        (3600, 3600, "1:00:00"),
        # Just under one hour stays mm:ss.
        (3599, 3599, "59:59"),
    ],
)
def test_format_timestamp(seconds, duration, expected):
    assert format_timestamp(seconds, duration) == expected


def test_format_timeline_exactly_one_hour_uses_hh_mm_ss():
    chapters = [
        {"start": 0, "end": 1800, "title": "开场白"},
        {"start": 1800, "end": 3600, "title": "资源对接"},
    ]
    assert format_timeline(chapters, 3600) == "0:00:00 开场白\n0:30:00 资源对接"


def test_format_timeline_short_program_uses_mm_ss():
    chapters = [
        {"start": 0, "end": 900, "title": "开场白"},
        {"start": 900, "end": 1800, "title": "资源对接"},
    ]
    assert format_timeline(chapters, 1800) == "00:00 开场白\n15:00 资源对接"


def test_format_timeline_long_program_uses_hh_mm_ss():
    chapters = [
        {"start": 0, "end": 1800, "title": "开场白"},
        {"start": 1800, "end": 3720, "title": "资源对接"},
    ]
    assert format_timeline(chapters, 3720) == "0:00:00 开场白\n0:30:00 资源对接"


def test_format_timeline_hour_boundary_line():
    chapters = [
        {"start": 0, "end": 3599, "title": "上半场"},
        {"start": 3599, "end": 3720, "title": "下半场"},
    ]
    assert format_timeline(chapters, 3720) == "0:00:00 上半场\n0:59:59 下半场"


# ---- AC3 + pipeline: failure writes nothing, success writes one row ----

def _segments():
    return load_segments()["segments"]


def test_pipeline_success_writes_one_chapter_row(tmp_path):
    db = tmp_path / "out.sqlite"
    result = run_pipeline(
        lambda: [
            {"start_seq": 0, "end_seq": 900, "title": "开场白"},
            {"start_seq": 900, "end_seq": 1800, "title": "资源对接"},
        ],
        _segments(),
        1800,
        PROMPT_VERSION,
        db,
    )
    assert result["ok"] is True
    assert result["wrote"] is True
    assert result["timeline"] == "00:00 开场白\n15:00 资源对接"
    conn = open_store(db)
    try:
        assert count_chapters(conn) == 1
        rows = read_chapters(conn)
        assert rows[0]["output_type"] == "chapters"
        assert rows[0]["source"] == "ai"
        assert rows[0]["prompt_version"] == PROMPT_VERSION
    finally:
        conn.close()


def test_pipeline_model_failure_writes_nothing(tmp_path):
    db = tmp_path / "out.sqlite"

    def failing_model():
        raise RuntimeError("model timeout")

    result = run_pipeline(failing_model, _segments(), 1800, PROMPT_VERSION, db)
    assert result["ok"] is False
    assert result["step_failed"] is True
    assert result["wrote"] is False
    conn = open_store(db)
    try:
        assert count_chapters(conn) == 0
    finally:
        conn.close()


def test_pipeline_single_chapter_after_calibration_writes_nothing(tmp_path):
    db = tmp_path / "out.sqlite"
    result = run_pipeline(
        lambda: [{"start_seq": 0, "end_seq": 1800, "title": "整期"}],
        _segments(),
        1800,
        PROMPT_VERSION,
        db,
    )
    assert result["ok"] is False
    assert result["step_failed"] is True
    assert result["wrote"] is False
    conn = open_store(db)
    try:
        assert count_chapters(conn) == 0
    finally:
        conn.close()


def test_pipeline_empty_model_result_writes_nothing(tmp_path):
    db = tmp_path / "out.sqlite"
    result = run_pipeline(lambda: [], _segments(), 1800, PROMPT_VERSION, db)
    assert result["ok"] is False
    assert result["step_failed"] is True
    assert result["wrote"] is False
    conn = open_store(db)
    try:
        assert count_chapters(conn) == 0
    finally:
        conn.close()

# ---- M4: model start_seq/end_seq -> calibrate start/end (seconds) ----

def test_convert_model_chapters_maps_seq_to_seconds():
    raw = [
        {"start_seq": 0, "end_seq": 900, "title": "开场白"},
        {"start_seq": 900, "end_seq": 1800, "title": "资源对接", "unit": "s"},
    ]
    assert convert_model_chapters(raw) == [
        {"start": 0, "end": 900, "title": "开场白"},
        {"start": 900, "end": 1800, "title": "资源对接"},
    ]


def test_convert_model_chapters_float_seconds_truncate():
    raw = [{"start_seq": 0.0, "end_seq": 900.9, "title": "开场白"}]
    assert convert_model_chapters(raw) == [
        {"start": 0, "end": 900, "title": "开场白"}
    ]


@pytest.mark.parametrize(
    "raw",
    [
        [{"start_seq": 0, "title": "缺 end_seq"}],
        [{"end_seq": 900, "title": "缺 start_seq"}],
        [{"start_seq": 0, "end_seq": 900, "title": "毫秒", "unit": "ms"}],
        [{"start_seq": 0, "end_seq": 900, "title": "毫秒", "unit": "milliseconds"}],
        [{"start_seq": "0", "end_seq": 900, "title": "字符串"}],
        [{"start_seq": 0, "end_seq": None, "title": "空值"}],
        [{"start_seq": True, "end_seq": 900, "title": "布尔值"}],
        {"start_seq": 0, "end_seq": 900},
        ["not-a-dict"],
    ],
    ids=[
        "missing-end-seq",
        "missing-start-seq",
        "unit-ms",
        "unit-milliseconds",
        "string-seq",
        "none-seq",
        "bool-seq",
        "not-a-list",
        "chapter-not-a-dict",
    ],
)
def test_convert_model_chapters_rejects_illegal_input(raw):
    with pytest.raises(ValueError):
        convert_model_chapters(raw)


def test_convert_model_chapters_accepts_explicit_seconds_unit():
    raw = [
        {"start_seq": 0, "end_seq": 900, "title": "a", "unit": "seconds"},
        {"start_seq": 900, "end_seq": 1800, "title": "b", "unit": "sec"},
    ]
    assert convert_model_chapters(raw) == [
        {"start": 0, "end": 900, "title": "a"},
        {"start": 900, "end": 1800, "title": "b"},
    ]


# ---- M6: illegal model structure / calibration error -> step fails, no write ----

def _assert_pipeline_failed_without_write(result, db):
    assert result["ok"] is False
    assert result["step_failed"] is True
    assert result["wrote"] is False
    conn = open_store(db)
    try:
        assert count_chapters(conn) == 0
    finally:
        conn.close()


def test_pipeline_illegal_structure_missing_field_writes_nothing(tmp_path):
    db = tmp_path / "out.sqlite"
    result = run_pipeline(
        lambda: [{"start_seq": 0, "title": "缺 end_seq"}],
        _segments(),
        1800,
        PROMPT_VERSION,
        db,
    )
    _assert_pipeline_failed_without_write(result, db)


def test_pipeline_illegal_structure_wrong_type_writes_nothing(tmp_path):
    db = tmp_path / "out.sqlite"
    result = run_pipeline(
        lambda: [
            {"start_seq": "0", "end_seq": 900, "title": "开场白"},
            {"start_seq": 900, "end_seq": 1800, "title": "资源对接"},
        ],
        _segments(),
        1800,
        PROMPT_VERSION,
        db,
    )
    _assert_pipeline_failed_without_write(result, db)


def test_pipeline_illegal_structure_not_a_list_writes_nothing(tmp_path):
    db = tmp_path / "out.sqlite"
    result = run_pipeline(
        lambda: {"start_seq": 0, "end_seq": 1800},
        _segments(),
        1800,
        PROMPT_VERSION,
        db,
    )
    _assert_pipeline_failed_without_write(result, db)


def test_pipeline_illegal_structure_millisecond_unit_writes_nothing(tmp_path):
    db = tmp_path / "out.sqlite"
    result = run_pipeline(
        lambda: [
            {"start_seq": 0, "end_seq": 900000, "title": "开场白", "unit": "ms"},
            {"start_seq": 900000, "end_seq": 1800000, "title": "资源对接", "unit": "ms"},
        ],
        _segments(),
        1800,
        PROMPT_VERSION,
        db,
    )
    _assert_pipeline_failed_without_write(result, db)


def test_pipeline_calibration_exception_writes_nothing(tmp_path):
    db = tmp_path / "out.sqlite"
    result = run_pipeline(
        lambda: [
            {"start_seq": 0, "end_seq": 900, "title": "开场白"},
            {"start_seq": 900, "end_seq": 1800, "title": "资源对接"},
        ],
        None,
        1800,
        PROMPT_VERSION,
        db,
    )
    _assert_pipeline_failed_without_write(result, db)
