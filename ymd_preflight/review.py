"""Local, read-only review helpers for matching evidence to an export."""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import math
from pathlib import Path
import re
import shutil
import subprocess


@dataclass(frozen=True)
class Finding:
    kind: str
    detail: str
    start: float | None = None
    end: float | None = None
    cue: int | None = None
    identity: str | None = None


@dataclass(frozen=True)
class FramePreview:
    image: bytes
    requested_seconds: float
    actual_seconds: float | None


def findings(report: dict) -> list[Finding]:
    # Coalesce nearly identical boundaries, not merely overlapping intervals.
    # Individual event arrays stay untouched in the full report.
    exact = [
        (float(span["start"]), float(span["end"]), kind.title())
        for kind, spans in report["events"].items() for span in spans
    ]
    groups: list[tuple[float, float, list[str]]] = []
    for start, end, kind in sorted(exact):
        if groups and abs(start - groups[-1][0]) <= .05 and abs(end - groups[-1][1]) <= .05:
            if kind not in groups[-1][2]:
                groups[-1][2].append(kind)
        else:
            groups.append((start, end, [kind]))
    audio_track = (report.get("audio") or {}).get("stream_index")
    rows = [
        Finding(" + ".join(kinds), "Review this interval; the edit may be intentional.", start, end,
                identity=f"event-audio-{audio_track}" if "Silence" in kinds else "event-picture")
        for start, end, kinds in groups
    ]
    subtitles = report.get("subtitles") or {}
    source = (subtitles.get("stream_index"), subtitles.get("file"))
    caption_groups = {}
    for index, issue in enumerate(subtitles.get("issues", [])):
        cue = issue.get("cue")
        start, end = issue.get("start_seconds"), issue.get("end_seconds")
        position = issue.get("cue_position")
        if position is not None:
            key = ("block", position)
        elif cue is not None:
            # Old reports did not store a block ordinal. Do not collapse reuse
            # of the same cue number at different times.
            key = ("cue-time", cue, start, end)
        else:
            key = ("file-issue", index)
        group = caption_groups.setdefault(key, {
            "cue": cue, "start": start, "end": end, "details": [],
        })
        if group["start"] is None and start is not None:
            group["start"], group["end"] = start, end
        if issue["message"] not in group["details"]:
            group["details"].append(issue["message"])
    rows.extend(Finding("Captions", "\n".join(group["details"]), group["start"], group["end"], group["cue"],
                        identity=f"caption:{source!r}:{key!r}")
                for key, group in caption_groups.items())
    groups_shown = {"black_events", "silence_events", "freeze_events", "subtitles"}
    rows.extend(Finding(check["title"], check["message"],
                        identity=f"check:{check['id']}:{audio_track if check['id'] in ('loudness', 'true_peak', 'av_duration', 'audio_present') else ''}")
                for check in report["checks"]
                if check["status"] in ("fail", "warn") and check["id"] not in groups_shown)
    return sorted(rows, key=lambda row: (row.start is None, row.start or 0.0))


def display_finding_detail(finding: Finding) -> str:
    """Explain heuristic cues without changing the saved review identity."""
    if finding.identity == "event-picture" or (finding.identity or "").startswith("event-audio-"):
        if "Black" in finding.kind.split(" + "):
            return ("Mostly dark under the selected threshold. Check for a title, fade, dark shot "
                    "or an unintended black insert.")
    return finding.detail


def clamp_time(seconds: float, duration: float | None) -> float:
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError("Review time must be finite and nonnegative.")
    if duration is not None and math.isfinite(duration) and duration > 0:
        # Leave room for the last frame, including low frame rate media.
        return min(seconds, max(0.0, duration - 0.15))
    return seconds


def context_bounds(seconds: float, duration: float | None) -> tuple[float, float]:
    seconds = clamp_time(seconds, duration)
    start = max(0.0, seconds - 3)
    end = seconds + 3
    if duration is not None and math.isfinite(duration) and duration > 0:
        end = min(end, duration)
    return start, end


def source_signature(path: Path) -> tuple[int, int, int, int]:
    info = path.stat()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _ffmpeg(video: Path, start: float, video_index: int, *, frame_clock: bool = False) -> list[str]:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("FFmpeg is required for review playback.")
    return [exe, "-hide_banner", "-loglevel", "info" if frame_clock else "error",
            *(["-copyts"] if frame_clock else []), "-nostdin", "-protocol_whitelist", "file,pipe",
            "-ss", f"{start:.6f}", "-i", str(video.resolve()), "-map", f"0:{video_index}"]


def _run_preview(arguments: list[str]) -> subprocess.CompletedProcess:
    result = subprocess.run(arguments, stdin=subprocess.DEVNULL, capture_output=True,
                            timeout=35, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode:
        raise RuntimeError("Could not decode this preview. Check the source and FFmpeg build.")
    return result


def _execute(arguments: list[str]) -> bytes:
    return _run_preview(arguments).stdout


def _format_start_time(video: Path) -> float | None:
    probe = shutil.which("ffprobe")
    if not probe:
        return None
    try:
        result = subprocess.run([
            probe, "-v", "error", "-protocol_whitelist", "file,pipe",
            "-show_entries", "format=start_time", "-of", "csv=p=0", str(video.resolve()),
        ], stdin=subprocess.DEVNULL, capture_output=True, timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        start = float(result.stdout) if result.returncode == 0 else math.nan
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    return start if math.isfinite(start) else None


def _relative_frame_time(log: bytes, start: float | None, seek: float) -> float | None:
    if start is None or not math.isfinite(start):
        return None
    # Read the timestamp from the same filter pass that produced this PNG.
    # Integer PTS × time base avoids the printed pts_time's rounded decimals.
    label = rb"^(\[Parsed_showinfo_\d+ @ [^\]\r\n]+\])"
    configs = re.findall(label + rb" config in time_base:\s*(\d+)/(\d+),", log, re.MULTILINE)
    first_frames = re.findall(label + rb" n:\s*0\s+pts:\s*(-?\d+)\s", log, re.MULTILINE)
    if len(configs) != 1 or len(first_frames) != 1 or configs[0][0] != first_frames[0][0]:
        return None
    _, numerator, denominator = configs[0]
    if not int(numerator) or not int(denominator):
        return None
    relative = float(int(first_frames[0][1]) * Fraction(int(numerator), int(denominator))
                     - Fraction(str(start)))
    # Don't assert a timestamp if accurate seek and the reported origin disagree.
    return max(0.0, relative) if relative >= max(0.0, seek) - .000002 else None


def preview_frame_timed(video: Path, seconds: float, duration: float | None, video_index: int,
                        *, format_start_seconds: float | None = None) -> FramePreview:
    """Decode a still and measure its offset from the start of the export, when known.

    The supplied format origin must be a verified ffprobe format.start_time,
    not a stream start or a guessed zero. If absent, this function probes it.
    """
    timestamp = clamp_time(seconds, duration)
    result = _run_preview(_ffmpeg(video, timestamp, video_index, frame_clock=True)
                          + ["-an", "-frames:v", "1", "-vf",
                             "showinfo,scale=520:300:force_original_aspect_ratio=decrease,setsar=1",
                             "-c:v", "png", "-threads", "1", "-fps_mode", "passthrough",
                             "-f", "image2pipe", "pipe:1"])
    image = result.stdout
    if not image:
        raise RuntimeError("No video frame was available at this time.")
    start = _format_start_time(video) if format_start_seconds is None else format_start_seconds
    return FramePreview(image, timestamp, _relative_frame_time(result.stderr, start, timestamp))


def preview_frame(video: Path, seconds: float, duration: float | None, video_index: int) -> bytes:
    timestamp = clamp_time(seconds, duration)
    image = _execute(_ffmpeg(video, timestamp, video_index)
                     + ["-an", "-frames:v", "1", "-vf", "scale=520:300:force_original_aspect_ratio=decrease,"
                        "setsar=1", "-c:v", "png", "-threads", "1", "-f", "image2pipe", "pipe:1"])
    if not image:
        raise RuntimeError("No video frame was available at this time.")
    return image


def context_clip(video: Path, output: Path, seconds: float, duration: float | None,
                 video_index: int, audio_index: int | None) -> Path:
    start, end = context_bounds(seconds, duration)
    command = _ffmpeg(video, start, video_index)
    command += ["-map", f"0:{audio_index}"] if audio_index is not None else ["-an"]
    command += ["-t", f"{end-start:.6f}", "-vf", "scale=640:640:force_original_aspect_ratio=decrease:"
                "force_divisible_by=2,setsar=1", "-c:v", "libx264", "-threads", "2", "-preset", "veryfast",
                "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", "-n", str(output)]
    _execute(command)
    if not output.is_file() or output.stat().st_size == 0:
        raise RuntimeError("No context clip was available at this time.")
    return output
