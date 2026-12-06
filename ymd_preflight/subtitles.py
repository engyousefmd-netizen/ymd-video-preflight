"""Read-only, dependency-free checks for UTF-8 SubRip subtitle files."""

from __future__ import annotations

import html
import re
import stat
import unicodedata
from pathlib import Path

from .profiles import SUBTITLE_COUNT_MODES


MAX_FILE_BYTES = 10 * 1024 * 1024

_TIMING = re.compile(
    r"^\s*(\d{2}):([0-5]\d):([0-5]\d),(\d{3})\s*-->\s*"
    r"(\d{2}):([0-5]\d):([0-5]\d),(\d{3})\s*$",
    re.ASCII,
)
_HTML_TAG = re.compile(r"</?[A-Za-z][^>]*>")
_BLOCK_BREAK = re.compile(r"\n[ \t]*\n(?:[ \t]*\n)*")


def _milliseconds(parts: tuple[str, ...]) -> int:
    hours, minutes, seconds, milliseconds = map(int, parts)
    return ((hours * 60 + minutes) * 60 + seconds) * 1000 + milliseconds


def _issue_adder(result: dict):
    def issue(code: str, severity: str, cue: int | None, message: str, ar: str) -> None:
        result["issues"].append(
            {"code": code, "severity": severity, "cue": cue, "message": message, "message_ar": ar}
        )

    return issue


def _caption_length(line: str, count_mode: str) -> int:
    if count_mode == "codepoints":
        return len(line)
    # Keep a detached mark as one item. Ignore marks attached to a visible
    # character, not spacing signs or symbols. This is not full UAX #29.
    count, base = 0, False
    for char in line:
        category = unicodedata.category(char)
        if category in ("Mn", "Me"):
            count += int(not base)
        else:
            count += 1
            base = not char.isspace() and not category.startswith("C")
    return count


def audit_srt(
    path: Path,
    duration_seconds: float | None,
    max_chars_per_line: int = 42,
    max_cps: float = 20,
    max_lines: int = 2,
    *, count_mode: str = "codepoints",
) -> dict:
    """Audit a subtitle file without changing it.

    ``cue_count`` counts nonempty subtitle blocks, including malformed ones.
    Issue cue numbers use the file's cue index, or the block's position when
    that index is absent/invalid. Character counts are approximate Unicode
    code-point counts after removing HTML tags and decoding HTML entities;
    CPS includes spaces within lines but excludes line breaks and padding.
    The optional mode ignores attached nonspacing/enclosing marks.
    File, decoding and syntax errors are returned as ``fail`` issues.
    Readability, ordering and timeline checks are advisory ``warn`` issues.
    """
    path = Path(path)
    result = {"file": path.name, "cue_count": 0, "issues": []}

    issue = _issue_adder(result)

    def too_large() -> dict:
        issue(
            "srt_too_large", "fail", None,
            "Subtitle file exceeds the 10 MiB (10,485,760 bytes) limit.", "ملف الترجمة يتجاوز الحد: 10 ميبي بايت.",
        )
        return result

    try:
        file_stat = path.stat()
        if not stat.S_ISREG(file_stat.st_mode):
            issue("srt_read_error", "fail", None, "Subtitle path is not a regular file.", "مسار الترجمة لا يشير إلى ملف عادي.")
            return result
        if file_stat.st_size > MAX_FILE_BYTES:
            return too_large()
        # A bounded read also enforces the limit if the file grows after stat().
        with path.open("rb") as source:
            raw = source.read(MAX_FILE_BYTES + 1)
    except FileNotFoundError:
        issue("srt_file_missing", "fail", None, "Subtitle file was not found.", "ملف الترجمة غير موجود.")
        return result
    except OSError as exc:
        issue(
            "srt_read_error", "fail", None,
            f"Could not read subtitle file ({type(exc).__name__}).", f"تعذّرت قراءة ملف الترجمة ({type(exc).__name__}).",
        )
        return result

    if len(raw) > MAX_FILE_BYTES:
        return too_large()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        issue(
            "srt_encoding", "fail", None,
            "Subtitle file is not valid UTF-8; save it as UTF-8 or UTF-8 with BOM.", "ترميز ملف الترجمة غير صالح؛ احفظه بترميز UTF-8.",
        )
        return result

    return audit_srt_text(text, path.name, duration_seconds, max_chars_per_line, max_cps, max_lines, count_mode=count_mode)


def audit_srt_text(
    text: str,
    source_label: str,
    duration_seconds: float | None,
    max_chars_per_line: int = 42,
    max_cps: float = 20,
    max_lines: int = 2,
    *, count_mode: str = "codepoints",
) -> dict:
    """Audit already-decoded SRT, including locally extracted embedded tracks."""
    if count_mode not in SUBTITLE_COUNT_MODES:
        raise ValueError("Unknown subtitle count mode.")
    result = {"file": source_label, "cue_count": 0, "issues": []}
    add_issue = _issue_adder(result)
    position = None

    def issue(code: str, severity: str, cue: int | None, message: str, ar: str) -> None:
        add_issue(code, severity, cue, message, ar)
        if cue is not None and position is not None:
            result["issues"][-1]["cue_position"] = position

    text = text.removeprefix("\ufeff")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        issue("srt_empty", "fail", None, "Subtitle file contains no cues.", "ملف الترجمة لا يحتوي على مقاطع.")
        return result

    blocks = [block for block in _BLOCK_BREAK.split(text.strip("\n")) if block.strip()]
    result["cue_count"] = len(blocks)
    intervals: list[tuple[int, int, int, int]] = []
    cue_times: dict[int, tuple[float, float]] = {}
    previous_start: int | None = None
    previous_cue: int | None = None

    for position, block in enumerate(blocks, 1):
        lines = block.split("\n")
        first = lines[0].strip()
        cue = position
        timing_index = 1

        if first.isascii() and first.isdigit():
            try:
                cue = int(first)
            except ValueError:
                issue("srt_invalid_index", "fail", cue, "Cue index is too large to parse.", "رقم مقطع الترجمة أكبر من الحد المدعوم.")
            else:
                if cue < 1:
                    issue("srt_invalid_index", "fail", cue, "Cue index must be positive.", "رقم المقطع لازم يكون موجب.")
        elif "-->" in first or re.match(r"\d{2}:", first, re.ASCII):
            timing_index = 0
            issue(
                "srt_missing_index", "warn", cue,
                "Cue index is missing; the block position is used for reporting.", "رقم المقطع غير موجود؛ استخدمنا ترتيبه في الملف.",
            )
        else:
            issue("srt_invalid_index", "fail", cue, "Cue index is missing or malformed.", "رقم المقطع ناقص أو مكتوب بصيغة غير صحيحة.")

        if timing_index >= len(lines):
            issue("srt_missing_timestamp", "fail", cue, "Cue has no timing line.", "المقطع مفيهوش سطر توقيت.")
            continue

        timing_line = lines[timing_index].strip()
        timing = _TIMING.fullmatch(timing_line)
        if not timing:
            code = (
                "srt_malformed_timestamp"
                if "-->" in timing_line or ":" in timing_line
                else "srt_missing_timestamp"
            )
            issue(
                code, "fail", cue,
                "Expected a timing line in hh:mm:ss,mmm --> hh:mm:ss,mmm format.", "صيغة التوقيت المطلوبة: hh:mm:ss,mmm --> hh:mm:ss,mmm.",
            )
            continue

        start_ms = _milliseconds(timing.groups()[:4])
        end_ms = _milliseconds(timing.groups()[4:])
        valid_interval = end_ms > start_ms
        first_timed_issue = len(result["issues"])
        if not valid_interval:
            issue(
                "srt_invalid_interval", "fail", cue,
                "Cue end time must be later than its start time.", "وقت النهاية لازم يكون بعد البداية.",
            )
        else:
            if previous_start is not None and start_ms < previous_start:
                issue(
                    "srt_out_of_order", "warn", cue,
                    f"Cue starts before the preceding cue {previous_cue}.", f"المقطع يبدأ قبل المقطع السابق رقم {previous_cue}.",
                )
            previous_start, previous_cue = start_ms, cue
            intervals.append((start_ms, end_ms, cue, position))
            cue_times[position] = (start_ms / 1000, end_ms / 1000)

        if duration_seconds is not None and end_ms / 1000 > duration_seconds + 1e-6:
            issue(
                "srt_beyond_video", "warn", cue,
                f"Cue ends at {end_ms / 1000:.3f}s, beyond the video duration "
                f"of {duration_seconds:.3f}s.", f"المقطع ينتهي عند {end_ms / 1000:.3f} ثانية بعد نهاية الصورة عند {duration_seconds:.3f} ثانية.",
            )

        visible_lines = [
            html.unescape(_HTML_TAG.sub("", line))
            for line in lines[timing_index + 1:]
        ]
        if not any(line.strip() for line in visible_lines):
            issue("srt_empty_text", "warn", cue, "Cue has no visible subtitle text.", "مفيش نص ظاهر في المقطع.")
        if len(visible_lines) > max_lines:
            issue(
                "srt_too_many_lines", "warn", cue,
                f"Cue has {len(visible_lines)} lines; the configured limit is {max_lines}.", f"المقطع فيه {len(visible_lines)} سطور؛ الحد المضبوط {max_lines}.",
            )
        for line_number, line in enumerate(visible_lines, 1):
            length = _caption_length(line, count_mode)
            if length > max_chars_per_line:
                issue(
                    "srt_line_too_long", "warn", cue,
                    f"Text line {line_number} has approximately {length} characters; "
                    f"the configured limit is {max_chars_per_line}.", f"السطر {line_number} طوله حوالي {length} حرف؛ الحد المضبوط {max_chars_per_line}.",
                )

        if valid_interval:
            characters = sum(_caption_length(line.strip(), count_mode) for line in visible_lines)
            cps = characters * 1000 / (end_ms - start_ms)
            if cps > max_cps:
                issue(
                    "srt_high_cps", "warn", cue,
                    f"Reading speed is approximately {cps:.1f} characters/second; "
                    f"the configured limit is {max_cps:g}.", f"سرعة القراءة حوالي {cps:.1f} حرف/ث؛ الحد المضبوط {max_cps:g}.",
                )

        if valid_interval:
            for entry in result["issues"][first_timed_issue:]:
                entry.update(start_seconds=start_ms / 1000, end_seconds=end_ms / 1000)

    # Sort chronologically to avoid treating merely out-of-order, disjoint cues
    # as overlaps. Tracking the latest end also catches nested intervals.
    active_end = -1
    active_cue: int | None = None
    for start_ms, end_ms, cue, position in sorted(intervals, key=lambda item: (item[0], item[3])):
        if start_ms < active_end:
            issue("srt_overlap", "warn", cue, f"Cue overlaps cue {active_cue}.", f"المقطع بيتداخل مع المقطع رقم {active_cue}.")
            lo, hi = cue_times[position]
            result["issues"][-1].update(start_seconds=lo, end_seconds=hi)
        if end_ms > active_end:
            active_end, active_cue = end_ms, cue

    return result
