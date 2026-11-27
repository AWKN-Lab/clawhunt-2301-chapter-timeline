"""Chapter boundary calibration for S5-IP-014 (sample, fictional data only).

Pure functions: model chapters -> publishable timeline chapters.
Rules (from the problem statement):
  1) snap boundaries to segment boundaries, preferring pauses >= 0.8s;
  2) gaps merge into the previous chapter, overlaps cut at the next start;
  3) chapters shorter than 2 minutes merge into the shorter neighbour;
  4) first chapter starts at 00:00; last chapter ends at full duration;
  5) timeline text "mm:ss title" when the program is under 1 hour,
     "hh:mm:ss" when it is 1 hour or longer (duration >= 3600 s, so
     exactly 3600 s formats as 1:00:00, never 60:00);
  6) model failure or fewer than 2 chapters after calibration -> write
     nothing and mark the step failed (see src/pipeline.py).
Model chapters arrive as start_seq / end_seq; convert_model_chapters()
maps them to the start / end seconds calibrate_chapters() takes. The
sample only accepts seconds: a chapter carrying a millisecond (or any
non-seconds) unit is rejected, it must be converted to seconds first.
"""
from __future__ import annotations

PAUSE_MIN_SECONDS = 0.8
SNAP_WINDOW_SECONDS = 5.0
SNAP_FALLBACK_SECONDS = 2.0
SHORT_MIN_SECONDS = 120
MIN_CHAPTERS = 2
HOUR_THRESHOLD_SECONDS = 3600


def convert_model_chapters(raw_chapters):
    """Map model-returned chapters to calibrate_chapters() input.

    Model form: [{"start_seq": seconds, "end_seq": seconds,
                  "title": str, "unit": "s" (optional)}, ...]
    Calibrate form: [{"start": seconds, "end": seconds, "title": str}, ...]
    Sample boundary: only seconds are accepted. A chapter carrying a
    "unit" field must use a seconds unit ("s" / "seconds" / "sec");
    "ms" / "milliseconds" or any other unit raises ValueError -- convert
    to seconds before calling this function. A missing start_seq /
    end_seq, a non-numeric value, a boolean, a non-object chapter, or a
    non-list input also raises ValueError. Float seconds are truncated
    to whole seconds.
    """
    if not isinstance(raw_chapters, list):
        raise ValueError(
            "model chapters must be a list, got %s"
            % type(raw_chapters).__name__
        )
    out = []
    for i, ch in enumerate(raw_chapters):
        if not isinstance(ch, dict):
            raise ValueError("chapter %d is not an object" % i)
        for field in ("start_seq", "end_seq"):
            if field not in ch:
                raise ValueError("chapter %d is missing %s" % (i, field))
        unit = ch.get("unit", "s")
        if unit not in ("s", "seconds", "sec"):
            raise ValueError(
                "chapter %d has unsupported unit %r: sample only accepts "
                "seconds, convert to seconds first" % (i, unit)
            )
        start = ch["start_seq"]
        end = ch["end_seq"]
        if (
            isinstance(start, bool)
            or isinstance(end, bool)
            or not isinstance(start, (int, float))
            or not isinstance(end, (int, float))
        ):
            raise ValueError(
                "chapter %d start_seq/end_seq must be numbers (seconds)" % i
            )
        out.append(
            {"start": int(start), "end": int(end), "title": str(ch.get("title", ""))}
        )
    return out


def _clamp(value, duration):
    """Clamp one timestamp into [0, duration] (out-of-bounds guard)."""
    return max(0, min(duration, value))


def _snap(value, boundaries):
    """Snap one boundary to the nearest segment boundary.

    Prefer a boundary whose pause_after is >= PAUSE_MIN_SECONDS within
    SNAP_WINDOW_SECONDS; otherwise fall back to the nearest segment
    boundary within SNAP_FALLBACK_SECONDS; otherwise keep the value.
    """
    best = None
    for pos, pause in boundaries:
        if pause >= PAUSE_MIN_SECONDS and abs(pos - value) <= SNAP_WINDOW_SECONDS:
            if best is None or abs(pos - value) < abs(best - value):
                best = pos
    if best is not None:
        return best
    for pos, pause in boundaries:
        if abs(pos - value) <= SNAP_FALLBACK_SECONDS:
            if best is None or abs(pos - value) < abs(best - value):
                best = pos
    return best if best is not None else value


def calibrate_chapters(chapters, segments, duration):
    """Calibrate model-returned chapters into a publishable timeline.

    chapters: [{"start": seconds, "end": seconds, "title": str}, ...]
    segments: [{"start": seconds, "end": seconds, "pause_after": seconds}]
    duration: full program length in seconds.
    Returns a new list; the input is not mutated.
    """
    boundaries = [(s["end"], s.get("pause_after", 0.0)) for s in segments]
    out = []
    for ch in chapters:
        c = {"start": int(ch["start"]), "end": int(ch["end"]), "title": str(ch["title"])}
        c["start"] = _clamp(c["start"], duration)
        c["end"] = _clamp(c["end"], duration)
        c["start"] = _snap(c["start"], boundaries)
        c["end"] = _snap(c["end"], boundaries)
        out.append(c)
    out.sort(key=lambda c: (c["start"], c["end"]))
    if not out:
        return out
    out[0]["start"] = 0  # FIRST_START: first chapter starts at 00:00
    out[-1]["end"] = duration  # LAST_END: last chapter ends at full duration
    for _ in range(3):
        changed = False
        for i in range(len(out) - 1):
            # JUNCTION: the next chapter's start wins, so a gap merges into
            # the previous chapter and an overlap is cut at the next start.
            if out[i]["end"] != out[i + 1]["start"]:
                out[i]["end"] = out[i + 1]["start"]
                changed = True
        kept = [c for c in out if c["end"] > c["start"]]
        if len(kept) != len(out):
            out = kept
            changed = True
        if not out:
            return out
        out[0]["start"] = 0
        out[-1]["end"] = duration
        if not changed:
            break
    # SHORT_MERGE: a chapter shorter than 2 minutes merges into the
    # shorter neighbour (ties go to the previous chapter).
    while len(out) > 1:
        short_idx = next(
            (i for i, c in enumerate(out) if c["end"] - c["start"] < SHORT_MIN_SECONDS),
            None,
        )
        if short_idx is None:
            break
        short = out[short_idx]
        if short_idx == 0:
            out[1]["start"] = short["start"]
        elif short_idx == len(out) - 1:
            out[-2]["end"] = short["end"]
        else:
            prev_len = out[short_idx - 1]["end"] - out[short_idx - 1]["start"]
            next_len = out[short_idx + 1]["end"] - out[short_idx + 1]["start"]
            if prev_len <= next_len:
                out[short_idx - 1]["end"] = short["end"]
            else:
                out[short_idx + 1]["start"] = short["start"]
        del out[short_idx]
        for j in range(len(out) - 1):
            out[j]["end"] = out[j + 1]["start"]
        out[0]["start"] = 0
        out[-1]["end"] = duration
    return out


def format_timestamp(seconds, duration_seconds):
    """Format one timestamp: mm:ss under 1 hour, hh:mm:ss at/over 1 hour.

    The switch is duration_seconds >= 3600, so a program of exactly
    3600 s formats 3600 as 1:00:00, never 60:00.
    """
    seconds = int(seconds)
    if duration_seconds >= HOUR_THRESHOLD_SECONDS:
        hours, rem = divmod(seconds, 3600)
        minutes, secs = divmod(rem, 60)
        return "%d:%02d:%02d" % (hours, minutes, secs)
    minutes, secs = divmod(seconds, 60)
    return "%02d:%02d" % (minutes, secs)


def format_timeline(chapters, duration_seconds):
    """Render timeline text, one "mm:ss title" (or "hh:mm:ss title") line per chapter."""
    return "\n".join(
        "%s %s" % (format_timestamp(c["start"], duration_seconds), c["title"])
        for c in chapters
    )


def validate_coverage(chapters, duration):
    """Check a calibrated timeline: full coverage, no gaps/overlaps, >= 2 chapters."""
    errors = []
    if len(chapters) < MIN_CHAPTERS:
        errors.append("fewer than 2 chapters: %d" % len(chapters))
    if not chapters:
        return errors
    if chapters[0]["start"] != 0:
        errors.append("first chapter does not start at 00:00")
    if chapters[-1]["end"] != duration:
        errors.append("last chapter does not end at full duration")
    for i, c in enumerate(chapters):
        if c["start"] < 0 or c["end"] > duration:
            errors.append("chapter %d out of bounds" % i)
        if c["end"] <= c["start"]:
            errors.append("chapter %d has no positive length" % i)
        if c["end"] - c["start"] < SHORT_MIN_SECONDS:
            errors.append("chapter %d shorter than 2 minutes" % i)
        if i > 0 and chapters[i - 1]["end"] != c["start"]:
            errors.append("gap or overlap between chapter %d and %d" % (i - 1, i))
    return errors
