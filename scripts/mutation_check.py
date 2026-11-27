"""Mutation self-proof for #2301: each mutation must be caught by pytest.

M1: junction fix becomes a no-op -> gap/overlap cases fail coverage.
M2: short-chapter threshold 120 -> 0 -> short chapters survive, coverage fails.
M3: first-chapter start forcing removed -> first-01 fails coverage.
M4: last-chapter end forcing removed -> gap-02 fails coverage.
M5: hour-format threshold 3600 -> 10**9 -> 1:00:00 formats as 60:00.
M6: minimum chapter count 2 -> 1 -> single-chapter pipeline writes a row.
M7: start clamping removed -> out-of-bounds case fails coverage.
M8: pause threshold 0.8 -> 99.0 -> snap-01 no longer snaps to the pause.
M9 (rework, M5): hour-format switch >= back to > -> exactly 3600 s
    formats as 60:00 instead of 1:00:00.
M10 (rework, M4): conversion maps end from start_seq -> mapped end is
    wrong and the calibrated timeline fails coverage.
M11 (rework, M6): unified except narrowed to (KeyError, TypeError) ->
    a ValueError from conversion escapes instead of failing the step.
Run: python3 scripts/mutation_check.py [python]
Exit 0 only if all 11 mutations are caught.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

MUTATIONS = [
    (
        "M1 junction-next-start-wins",
        "src/calibrate.py",
        'out[i]["end"] = out[i + 1]["start"]',
        'out[i]["end"] = out[i]["end"]',
        1,
    ),
    (
        "M2 short-threshold-120-to-0",
        "src/calibrate.py",
        "SHORT_MIN_SECONDS = 120",
        "SHORT_MIN_SECONDS = 0",
        1,
    ),
    (
        "M3 first-start-forcing",
        "src/calibrate.py",
        'out[0]["start"] = 0',
        'out[0]["start"] = out[0]["start"]',
        3,
    ),
    (
        "M4 last-end-forcing",
        "src/calibrate.py",
        'out[-1]["end"] = duration',
        'out[-1]["end"] = out[-1]["end"]',
        3,
    ),
    (
        "M5 hour-format-threshold",
        "src/calibrate.py",
        "if duration_seconds >= HOUR_THRESHOLD_SECONDS:",
        "if duration_seconds >= 10 ** 9:",
        1,
    ),
    (
        "M6 min-chapters-2-to-1",
        "src/calibrate.py",
        "MIN_CHAPTERS = 2",
        "MIN_CHAPTERS = 1",
        1,
    ),
    (
        "M7 start-clamping",
        "src/calibrate.py",
        "return max(0, min(duration, value))",
        "return value",
        1,
    ),
    (
        "M8 pause-threshold-0.8-to-99",
        "src/calibrate.py",
        "PAUSE_MIN_SECONDS = 0.8",
        "PAUSE_MIN_SECONDS = 99.0",
        1,
    ),
    (
        "M9 hour-switch-gte-to-gt",
        "src/calibrate.py",
        "if duration_seconds >= HOUR_THRESHOLD_SECONDS:",
        "if duration_seconds > HOUR_THRESHOLD_SECONDS:",
        1,
    ),
    (
        "M10 convert-end-from-start-seq",
        "src/calibrate.py",
        '"end": int(end)',
        '"end": int(start)',
        1,
    ),
    (
        "M11 unified-except-narrowed",
        "src/pipeline.py",
        "except Exception as exc:",
        "except (KeyError, TypeError) as exc:",
        1,
    ),
]

IGNORE = shutil.ignore_patterns(
    ".venv", "__pycache__", ".pytest_cache", "evidence", "reports", ".git"
)


def _resolve_py(arg):
    """Resolve the test interpreter to an absolute path (setup.sh may pass
    a repo-relative path, but the mutated copies run in a temp dir)."""
    if os.path.sep in arg:
        return os.path.abspath(arg)
    found = shutil.which(arg)
    return found or arg


def main():
    py = _resolve_py(sys.argv[1] if len(sys.argv) > 1 else sys.executable)
    results = []
    for name, rel, old, new, expected_count in MUTATIONS:
        # TemporaryDirectory must live outside the repo: setup.sh sets
        # TMPDIR to $PWD/.tmp-pip while creating .venv, and a temp dir
        # inside the repo would be copied into itself by copytree.
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
            dest = Path(tmp) / "repo"
            shutil.copytree(ROOT, dest, ignore=IGNORE)
            target = dest / rel
            text = target.read_text(encoding="utf-8")
            assert text.count(old) == expected_count, (
                name,
                "expected %d occurrence(s), found %d" % (expected_count, text.count(old)),
            )
            target.write_text(text.replace(old, new), encoding="utf-8")
            proc = subprocess.run(
                [py, "-m", "pytest", "-q", "tests/"],
                cwd=dest,
                capture_output=True,
                text=True,
            )
            caught = proc.returncode != 0
            print("%s: %s" % (name, "CAUGHT" if caught else "MISSED"))
            if not caught:
                print(proc.stdout[-2000:])
            results.append(caught)
    print(
        "MUTATION CHECK: %s (%d/%d)"
        % ("PASS" if all(results) else "FAIL", sum(results), len(results))
    )
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
