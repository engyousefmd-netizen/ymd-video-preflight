"""Bounded, silent, in-memory decoded video for the desktop finding preview."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import subprocess

from .review import _execute, _ffmpeg, context_bounds

_WIDTH, _HEIGHT, _FPS = 416, 234, 8
_MAX_FRAMES = 6 * _FPS
_FRAME_BYTES = _WIDTH * _HEIGHT * 3
_PPM_HEADER = f"P6\n{_WIDTH} {_HEIGHT}\n255\n".encode("ascii")


@dataclass(frozen=True)
class InlineClip:
    start: float
    end: float
    fps: int
    frames: tuple[bytes, ...]

    @property
    def interval_ms(self) -> int:
        return round(1000 / self.fps)


def decode_inline_context(video: Path, seconds: float, duration: float | None,
                          video_index: int) -> InlineClip:
    """Decode up to six seconds around an export timestamp, without audio.

    Frame timestamps are nominal at this low preview rate. For precise
    inspection, use the full export, not these sampled pictures.
    """
    start, end = context_bounds(seconds, duration)
    if type(video_index) is not int or video_index < 0:
        raise ValueError("Video stream index must be a nonnegative integer.")
    if not video.is_file():
        raise ValueError("Choose a local video file to preview.")
    transform = (
        f"fps={_FPS}:start_time=0:round=down,"
        f"scale='max(2,trunc(min({_WIDTH}, {_HEIGHT}*dar)/2)*2)':"
        f"'max(2,trunc(min({_HEIGHT}, {_WIDTH}/dar)/2)*2)',setsar=1,"
        f"pad={_WIDTH}:{_HEIGHT}:(ow-iw)/2:(oh-ih)/2"
    )
    # Exact fixed-size RGB output and a hard frame cap bound memory, even if
    # the source reports a malformed stream length or strange dimensions.
    try:
        raw = _execute(
            _ffmpeg(video, start, video_index)
            + ["-an", "-sn", "-dn", "-filter_threads", "1", "-t", f"{end-start:.6f}", "-vf", transform,
               "-frames:v", str(_MAX_FRAMES), "-c:v", "rawvideo", "-pix_fmt",
               "rgb24", "-threads", "1", "-f", "rawvideo", "pipe:1"]
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError("The inline video preview took too long to decode.") from None
    if not raw or len(raw) % _FRAME_BYTES or len(raw) > _MAX_FRAMES * _FRAME_BYTES:
        raise RuntimeError("No complete inline preview frames were available.")
    frames = tuple(_PPM_HEADER + raw[offset:offset + _FRAME_BYTES]
                   for offset in range(0, len(raw), _FRAME_BYTES))
    # For an unknown or overreported duration, avoid a phantom tail in the UI.
    return InlineClip(start, min(end, start + len(frames) / _FPS), _FPS, frames)
