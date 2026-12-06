"""Plan independent local scans and compare compatible preflight reports."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict, deque
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import tempfile
from typing import Iterable

MAX_REPORT_BYTES = 16 * 1024 * 1024
_MAX_ALERTS = 50_000
_MAX_EDGES = 200_000
_EVENT_LABELS = {"black": "Black frames", "silence": "Silence", "freeze": "Frozen frames"}
_EVENT_CHECKS = {"black_events", "silence_events", "freeze_events", "subtitles"}
_SUBTITLE_UNAVAILABLE = {
    "srt_file_missing", "srt_read_error", "srt_encoding", "srt_too_large",
}


@dataclass(frozen=True)
class Alert:
    kind: str
    label: str
    start: float | None = None
    end: float | None = None


@dataclass(frozen=True)
class Comparison:
    fixed: tuple[Alert, ...]
    remaining: tuple[Alert, ...]
    new: tuple[Alert, ...]


@dataclass(frozen=True)
class BatchEntry:
    video: Path
    subtitles: Path | None
    output: Path
    warning: str | None = None
    error: str | None = None


def read_report(path: Path) -> dict:
    """Read a local report without accepting directories, pipes, or unbounded input."""
    path = Path(path).expanduser().resolve(strict=True)
    if not path.is_file():
        raise ValueError("Choose an existing local report.json file.")
    with path.open("rb") as handle:
        raw = handle.read(MAX_REPORT_BYTES + 1)
    if len(raw) > MAX_REPORT_BYTES:
        raise ValueError("This report exceeds the 16 MiB comparison limit.")
    try:
        report = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError) as exc:
        raise ValueError("This is not a readable preflight JSON report.") from exc
    if not isinstance(report, dict):
        raise ValueError("The report must be a JSON object.")
    return report


def _obj(value, key: str, *, optional: bool = False) -> dict | None:
    if value is None and optional:
        return None
    if not isinstance(value, dict):
        raise ValueError(f"Invalid or missing report section: {key}.")
    return value


def _objects(value, key: str) -> list[dict]:
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise ValueError(f"Invalid or missing report list: {key}.")
    return value


def _number(value, key: str, *, optional: bool = False) -> float | None:
    if value is None and optional:
        return None
    try:
        if not isinstance(value, (float, int)) or isinstance(value, bool):
            raise ValueError
        if not math.isfinite(value) or value < 0:
            raise ValueError
        return float(value)
    except (OverflowError, ValueError) as exc:
        raise ValueError(f"Invalid report value: {key}.") from exc


def _text(value, key: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"Invalid or missing report value: {key}.")
    return value


def _stream_index(stream: dict | None, key: str) -> int | None:
    if stream is None:
        return None
    index = stream.get("stream_index")
    if not isinstance(index, int) or isinstance(index, bool) or index < 0:
        raise ValueError(f"The selected {key} stream cannot be identified.")
    return index


def _subtitle_scope(subtitles: dict | None) -> tuple:
    if subtitles is None:
        return ("off",)
    # Older reports predate embedded caption mode and can only be external SRT.
    index = subtitles.get("stream_index")
    if index is None:
        return ("external",)
    return ("embedded", _stream_index(subtitles, "subtitle"))


def _compatibility(report: dict) -> tuple[tuple, float, float | None]:
    report = _obj(report, "report")
    schema = report.get("schema_version")
    tool = _obj(report.get("tool"), "tool")
    if schema != "1.0" or tool.get("name") != "YMD Video Preflight":
        raise ValueError("Choose a supported YMD Video Preflight report (schema 1.0).")
    profile = _obj(report.get("profile"), "profile")
    analysis = _obj(report.get("analysis"), "analysis")
    if not profile or analysis.get("full_scan") is not True:
        raise ValueError("Both reports must be from complete scans, not metadata-only or interrupted scans.")
    checks = _objects(report.get("checks"), "checks")
    if any(check.get("status") == "fail" and
           check.get("id") in ("source_changed", "scan_complete", "decode_integrity") for check in checks):
        raise ValueError("A failed decode or changed source makes the scan unreliable. Rerun the scan.")
    engines = _obj(analysis.get("engine_versions"), "engine versions")
    source = _obj(report.get("source"), "source")
    video = _obj(report.get("video"), "video", optional=True)
    audio = _obj(report.get("audio"), "audio", optional=True)
    subtitles = _obj(report.get("subtitles"), "subtitles", optional=True)
    if subtitles is not None and any(
        issue.get("code") in _SUBTITLE_UNAVAILABLE
        for issue in _objects(subtitles.get("issues"), "subtitle issues")
    ):
        raise ValueError("Subtitle coverage is incomplete. Rerun both scans with readable captions.")
    if video is None:
        raise ValueError("Both reports must contain a selected video stream.")
    duration = _number(source.get("duration_seconds"), "duration")
    if duration <= 0:
        raise ValueError("Both reports need a known positive duration.")
    picture_duration = _number(video.get("duration_seconds"), "picture duration", optional=True)
    version = _text(tool.get("version"), "tool version")
    if any(not isinstance(engines.get(name), str) or engines.get(name) in ("", "unavailable")
           for name in ("ffmpeg", "ffprobe")):
        raise ValueError("The scan engine versions could not be verified.")
    # A pre-setting report used the documented legacy code-point count.
    profile = {"subtitle_count_mode": "codepoints", **profile}
    if subtitles is None:
        profile["subtitle_count_mode"] = "codepoints"
    settings = (schema, version, profile, engines, _stream_index(video, "video"), _stream_index(audio, "audio"),
                _subtitle_scope(subtitles))
    return settings, duration, picture_duration


def _alerts(report: dict) -> list[tuple[tuple, Alert]]:
    rows = []
    events = _obj(report.get("events"), "events")
    for kind, label in _EVENT_LABELS.items():
        for event in _objects(events.get(kind), kind):
            start, end = (_number(event.get(key), key) for key in ("start", "end"))
            if end <= start:
                raise ValueError("The report contains an invalid interval.")
            rows.append(((kind,), Alert(kind, label, start, end)))

    subtitles = report.get("subtitles")
    if subtitles is not None:
        for issue in _objects(subtitles.get("issues"), "subtitle issues"):
            code = _text(issue.get("code"), "subtitle issue code")
            cue = issue.get("cue")
            if cue is not None and (not isinstance(cue, int) or isinstance(cue, bool) or cue < 0):
                raise ValueError("A subtitle finding contains an invalid cue number.")
            start = _number(issue.get("start_seconds"), "cue start", optional=True)
            end = _number(issue.get("end_seconds"), "cue end", optional=True)
            if (start is None) != (end is None) or (start is not None and end <= start):
                raise ValueError("A subtitle finding contains an invalid time range.")
            label = _text(issue.get("message"), "subtitle issue message")
            # A timed cue can be renumbered during subtitle fixes; match by actual
            # range. If timing was not recorded, only match the reported cue ID.
            key = ("subtitles", code, "timed") if start is not None else ("subtitles", code, "untimed", cue)
            rows.append((key, Alert("subtitles", f"Cue {cue}: {label}" if cue is not None else label, start, end)))

    for check in report["checks"]:
        identifier = _text(check.get("id"), "check id")
        status = check.get("status")
        if status not in ("pass", "warn", "fail", "info"):
            raise ValueError("A finding has an invalid status.")
        if status not in ("warn", "fail") or identifier in _EVENT_CHECKS:
            continue
        title = _text(check.get("title"), "check title")
        rows.append((("check", identifier), Alert("check", f"{title}: {_text(check.get('message'), 'check message')}")))
    if len(rows) > _MAX_ALERTS:
        raise ValueError("This report has too many findings for a reliable interactive comparison.")
    return rows


def _match(old: list[Alert], current: list[Alert], tolerance: float) -> tuple[set[int], set[int]]:
    if not old or not current:
        return set(), set()
    if old[0].start is None:
        # All alerts in an untimed group represent the same check or cue code.
        count = min(len(old), len(current))
        return set(range(count)), set(range(count))

    indexed = sorted((alert.start, i) for i, alert in enumerate(current))
    starts = [start for start, _ in indexed]
    neighbors: list[list[int]] = []
    query_count = 0
    for alert in old:
        start, end = alert.start, alert.end
        # Compare both endpoints; merely intersecting intervals are not equivalent.
        epsilon = tolerance + 1e-9
        left, right = bisect_left(starts, start - epsilon), bisect_right(starts, start + epsilon)
        query_count += right - left
        if query_count > _MAX_EDGES:
            raise ValueError("Too many nearly identical findings to compare reliably.")
        compatible = []
        for _, i in indexed[left:right]:
            if abs(current[i].end - end) <= epsilon:
                compatible.append(i)
        compatible.sort(key=lambda i: (abs(current[i].start - start) + abs(current[i].end - end), i))
        neighbors.append(compatible)

    # One-to-one maximum-cardinality matching: a duplicate counts once per
    # actual occurrence. An augmenting path avoids greedy false fixed/new pairs.
    old_to_new: dict[int, int] = {}
    new_to_old: dict[int, int] = {}
    for begin in range(len(old)):
        agenda = deque((begin,))
        visited = {begin}
        parent: dict[int, int] = {}
        while agenda:
            old_index = agenda.popleft()
            for new_index in neighbors[old_index]:
                if new_index in parent:
                    continue
                parent[new_index] = old_index
                occupant = new_to_old.get(new_index)
                if occupant is None:
                    incoming: int | None = new_index
                    while incoming is not None:
                        back = parent[incoming]
                        previous = old_to_new.get(back)
                        old_to_new[back] = incoming
                        new_to_old[incoming] = back
                        incoming = previous
                    agenda.clear()
                    break
                if occupant not in visited:
                    visited.add(occupant)
                    agenda.append(occupant)
    return set(old_to_new), set(new_to_old)


def compare_reports(before: dict, after: dict, *, unchanged_cut: bool,
                    tolerance_seconds: float = 0.10) -> Comparison:
    """Report disappearing, remaining, and new detections, not verified edits.

    The editor must affirm the timeline's cut did not change; file duration
    alone does not prove it. Equivalent scan configuration and coverage are
    also required. The new report's labels describe remaining occurrences.
    """
    if unchanged_cut is not True:
        raise ValueError("Confirm that the edit/cut and timeline alignment did not change before comparing.")
    tolerance = _number(tolerance_seconds, "matching tolerance")
    if tolerance > 0.5:
        raise ValueError("Use a matching tolerance of at most 0.5 seconds.")
    params_before, duration_before, picture_before = _compatibility(before)
    params_after, duration_after, picture_after = _compatibility(after)
    if params_before[2]["subtitle_count_mode"] != params_after[2]["subtitle_count_mode"]:
        raise ValueError("Use the same subtitle character-count rule in both scans before comparing.")
    if params_before != params_after:
        raise ValueError("Reports must use the same tool/engine versions, profile, and selected stream coverage.")
    if abs(duration_before - duration_after) > 0.15 or (picture_before is None) != (picture_after is None) or (
        picture_before is not None and abs(picture_before - picture_after) > 0.15
    ):
        raise ValueError("The media or picture duration changed; these reports are not timeline-compatible.")

    older, newer = defaultdict(list), defaultdict(list)
    for key, alert in _alerts(before):
        older[key].append(alert)
    for key, alert in _alerts(after):
        newer[key].append(alert)
    fixed, remaining, new = [], [], []
    for key in dict.fromkeys((*older.keys(), *newer.keys())):
        old, current = older[key], newer[key]
        left, right = _match(old, current, tolerance)
        fixed.extend(item for i, item in enumerate(old) if i not in left)
        remaining.extend(item for i, item in enumerate(current) if i in right)
        new.extend(item for i, item in enumerate(current) if i not in right)

    def sorted_alerts(values):
        return tuple(sorted(values, key=lambda a: (a.start is None, a.start or 0.0, a.kind, a.label)))

    return Comparison(sorted_alerts(fixed), sorted_alerts(remaining), sorted_alerts(new))


def _find_srt(video: Path, siblings: list[Path]) -> tuple[Path | None, str | None]:
    candidates = []
    for path in siblings:
        if path.suffix.casefold() == ".srt" and path.stem.casefold() == video.stem.casefold():
            try:
                resolved = path.resolve(strict=True)
                if resolved.is_file() and resolved.parent == video.parent:
                    candidates.append(resolved)
            except (OSError, RuntimeError):
                continue
    if len(candidates) == 1:
        return candidates[0], None
    if len(candidates) > 1:
        return None, "Multiple same-name SRT files; no subtitles were selected automatically."
    return None, None


def prepare_batch(paths: Iterable[Path], output_root: Path) -> tuple[BatchEntry, ...]:
    """Reserve exclusive per-file output directories without editing any input.

    An invalid individual path returns an error entry, allowing the caller to
    continue. An invalid common report destination fails the whole setup.
    """
    output_root = Path(output_root).expanduser().resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    if not output_root.is_dir():
        raise ValueError("The batch destination must be a report directory.")
    entries = []
    seen: set[str] = set()
    directory_cache: dict[Path, list[Path] | None] = {}
    for input_path in paths:
        video = Path(input_path).expanduser()
        try:
            video = video.resolve(strict=True)
            if not video.is_file():
                raise ValueError("Choose an existing local video file.")
            key = os.path.normcase(os.fspath(video))
            if key in seen:
                raise ValueError("Already queued once; duplicate input skipped.")
            seen.add(key)

            if video.parent not in directory_cache:
                try:
                    directory_cache[video.parent] = list(video.parent.iterdir())
                except OSError:
                    directory_cache[video.parent] = None
            siblings = directory_cache[video.parent]
            if siblings is None:
                subtitles, warning = None, "Could not look for a same-name SRT."
            else:
                subtitles, warning = _find_srt(video, siblings)

            stem = "".join(c if c.isalnum() or c in "_-" else "_" for c in video.stem)[:42]
            target = Path(tempfile.mkdtemp(prefix=f"report-{stem or 'video'}-", dir=output_root))
            entries.append(BatchEntry(video, subtitles, target, warning=warning))
        except (OSError, RuntimeError, ValueError) as exc:
            entries.append(BatchEntry(video, None, output_root, error=str(exc)))
    return tuple(entries)
