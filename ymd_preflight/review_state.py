"""Local review decisions and export-to-timeline time conversion.

Decisions never change the report, source, or caption files. The default JSON
sidecar lives next to the report. An optional state directory instead groups
decisions by SHA-256 so rescans of the same bytes can reuse decisions. Changed
finding details or a different selected stream get a different finding key.
"""
from __future__ import annotations

from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from .review import Finding


DECISIONS = ("open", "intentional", "fixed")
_MAX_STATE_BYTES = 2_000_000
_DIGEST = re.compile(r"[0-9a-f]{64}")
_FPS = re.compile(r"[0-9]{1,6}(?:/[0-9]{1,6}|\.[0-9]{1,6})?")
_POSITION = re.compile(r"([0-9]{2}):([0-9]{2}):([0-9]{2}):([0-9]{2,3})")
_ALIASES = {
    "23.976": Fraction(24000, 1001),
    "29.97": Fraction(30000, 1001),
    "47.952": Fraction(48000, 1001),
    "59.94": Fraction(60000, 1001),
    "119.88": Fraction(120000, 1001),
}


def _fps(value: str | int | float | Fraction) -> tuple[Fraction, int]:
    raw = str(value).strip()
    if not _FPS.fullmatch(raw):
        raise ValueError("Enter FPS as a number or fraction, for example 25, 29.97 or 30000/1001.")
    try:
        key = raw.rstrip("0").rstrip(".") if "." in raw else raw
        rate = _ALIASES.get(key) or Fraction(raw)
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError("FPS must be a positive rate.") from exc
    if not 1 <= rate <= 120:
        raise ValueError("FPS must be between 1 and 120.")
    nominal = int(rate + Fraction(1, 2))
    return rate, nominal


def timeline_timecode(seconds: int | float | str | Fraction, start: str = "00:00:00:00",
                      fps: str | int | float | Fraction = "25") -> str:
    """Map elapsed seconds to non-drop HH:MM:SS:FF (wrap at 24 hours).

    Count whole decoded frame intervals using the exact rational FPS. Add the
    timeline offset in nominal counted frames. This is not a VFR source map
    and does not fix cuts or speed changes between an export and timeline.
    """
    rate, nominal = _fps(fps)
    if not isinstance(start, str):
        raise ValueError("Enter the timeline start as HH:MM:SS:FF.")
    raw = start.strip()
    if ";" in raw:
        raise ValueError("Drop-frame timecode is not supported; use a non-drop timeline.")
    match = _POSITION.fullmatch(raw)
    if not match:
        raise ValueError("Enter the timeline start as HH:MM:SS:FF.")
    hour, minute, second, frame = map(int, match.groups())
    if hour >= 24 or minute >= 60 or second >= 60 or frame >= nominal:
        raise ValueError("Timeline start has an out-of-range field for the chosen FPS.")
    try:
        elapsed = Fraction(str(seconds))
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError("Elapsed time must be a finite nonnegative number.") from exc
    if elapsed < 0:
        raise ValueError("Elapsed time must be a finite nonnegative number.")
    whole = elapsed * rate
    offset_frames = ((hour * 60 + minute) * 60 + second) * nominal + frame
    counted = (offset_frames + whole.numerator // whole.denominator) % (86400 * nominal)
    whole_seconds, frames = divmod(counted, nominal)
    hours, rest = divmod(whole_seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours:02}:{minutes:02}:{secs:02}:{frames:0{max(2, len(str(nominal - 1)))}d}"


class DecisionStore:
    """Load and safely persist open/intentional/fixed states, local only."""

    def __init__(self, report_path: Path | str, source_sha256: str,
                 *, state_dir: Path | str | None = None):
        if not isinstance(source_sha256, str) or not _DIGEST.fullmatch(source_sha256):
            raise ValueError("The source report must include a SHA-256 digest.")
        path = Path(report_path)
        self.path = (Path(state_dir) / f"{source_sha256}.json" if state_dir is not None
                     else path.parent / "review-decisions.json")
        self.source = source_sha256
        self._states = self._read()

    @staticmethod
    def _key(finding: Finding) -> str:
        data = json.dumps([finding.kind, finding.detail, finding.start, finding.end, finding.cue,
                           finding.identity], ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        return hashlib.sha256(data.encode("utf-8")).hexdigest()

    def _read(self) -> dict[str, str]:
        if self.path.is_symlink():
            raise ValueError("Review state cannot be a symbolic link.")
        try:
            with self.path.open("rb") as stream:
                encoded = stream.read(_MAX_STATE_BYTES + 1)
        except FileNotFoundError:
            return {}
        if len(encoded) > _MAX_STATE_BYTES:
            raise ValueError("Review state file is too large.")
        try:
            document = json.loads(encoded)
        except (ValueError, UnicodeError) as exc:
            raise ValueError("Review state file is not valid JSON and was not changed.") from exc
        if not isinstance(document, dict) or document.get("version") != 1:
            raise ValueError("Review state version is not recognized.")
        if document.get("source_sha256") != self.source:
            raise ValueError("Review state belongs to a different source file.")
        states = document.get("decisions")
        if not isinstance(states, dict) or any(not _DIGEST.fullmatch(key) or value not in DECISIONS
                                               for key, value in states.items()):
            raise ValueError("Review state contains invalid entries.")
        return states

    def get(self, finding: Finding) -> str:
        return self._states.get(self._key(finding), "open")

    def set(self, finding: Finding, status: str) -> None:
        if status not in DECISIONS:
            raise ValueError("Pick Open, Intentional or Fixed.")
        states = self._read()
        identity = self._key(finding)
        if status == "open":
            if identity not in states:
                self._states = states
                return
            states.pop(identity)
        else:
            states[identity] = status
        output = json.dumps({"version": 1, "source_sha256": self.source,
                             "decisions": states}, indent=2, sort_keys=True) + "\n"
        if len(output) > _MAX_STATE_BYTES:
            raise ValueError("Review state has too many entries.")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with NamedTemporaryFile("w", encoding="utf-8", dir=self.path.parent,
                                    prefix="review-", suffix=".tmp", delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(output)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        self._states = states
