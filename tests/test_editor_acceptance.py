"""End-to-end editorial controls with frame- and sample-defined inputs."""

import hashlib
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
import wave

from ymd_preflight.core import analyze, parse_events
from ymd_preflight.profiles import Profile


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg is required")
class EditorAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        workspace = tempfile.TemporaryDirectory(prefix="ymd editor acceptance ")
        cls.addClassCleanup(workspace.cleanup)
        directory = Path(workspace.name)
        cls.media = directory / "dark scene with intentional beats.mkv"
        video, audio = directory / "source.yuv", directory / "source.wav"
        width, height, fps, sample_rate = 96, 64, 25, 48000
        chroma = bytes([128]) * (width * height // 2)
        with video.open("wb") as stream:
            for frame in range(6 * fps):
                # Short dip [1, 1.24); sustained interior gap [2.4, 3.28);
                # sustained gap at EOF [5.2, 6). The moving control stays
                # deliberately dark but has substantial detail above black.
                if 25 <= frame < 31 or 60 <= frame < 82 or 130 <= frame:
                    luma = bytes([16]) * (width * height)
                else:
                    row = bytes(28 if (x + 2 * frame) % 19 < 8 else 52 for x in range(width))
                    luma = row * height
                stream.write(luma + chroma)
        tone_period = struct.pack("<100h", *([4000] * 50 + [-4000] * 50))
        with wave.open(str(audio), "wb") as stream:
            stream.setparams((1, 2, sample_rate, 0, "NONE", "not compressed"))
            for block in range(6 * sample_rate // 100):
                # Pause [1, 1.25); silent dropout [2.5, 3.6);
                # sustained silence at EOF [4.95, 6).
                quiet = 480 <= block < 600 or 1200 <= block < 1728 or 2376 <= block
                stream.writeframesraw(bytes(200) if quiet else tone_period)
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-f", "rawvideo",
            "-pixel_format", "yuv420p", "-video_size", f"{width}x{height}",
            "-framerate", str(fps), "-i", str(video), "-i", str(audio),
            "-c:v", "ffv1", "-c:a", "pcm_s16le", str(cls.media),
        ], check=True, capture_output=True, timeout=30)
        cls.original_hash = hashlib.sha256(cls.media.read_bytes()).hexdigest()
        cls.report = analyze(cls.media)
        tail_video = directory / "tail.yuv"
        for label, nonblack_final in (("eof", False), ("closed", True)):
            with tail_video.open("wb") as output:
                for frame in range(150):
                    is_black = 137 <= frame and (frame < 149 or not nonblack_final)
                    output.write(bytes([16 if is_black else 74]) * (width * height) + chroma)
            tail_media = directory / f"tail {label}.mov"
            subprocess.run([
                "ffmpeg", "-nostdin", "-v", "error", "-f", "rawvideo",
                "-pixel_format", "yuv420p", "-video_size", f"{width}x{height}",
                "-framerate", str(fps), "-i", str(tail_video), "-i", str(audio),
                "-af", "apad=pad_dur=1", "-c:v", "mpeg4", "-q:v", "2",
                "-c:a", "pcm_s16le", str(tail_media),
            ], check=True, capture_output=True, timeout=30)
            setattr(cls, f"tail_report_{label}", analyze(tail_media))

    def assert_spans(self, kind, expected, tolerance, report=None):
        events = (self.report if report is None else report)["events"][kind]
        self.assertEqual(len(events), len(expected), events)
        for event, (start, end) in zip(events, expected):
            with self.subTest(kind=kind, event=event):
                self.assertAlmostEqual(event["start"], start, delta=tolerance)
                self.assertAlmostEqual(event["end"], end, delta=tolerance)

    def test_dark_motion_and_short_dip_are_not_sustained_black(self):
        # FFmpeg builds differ on whether the EOF marker is at the last
        # frame timestamp or its exclusive end. Allow one video frame.
        self.assert_spans("black", [(2.40, 3.28), (5.20, 6.00)], .041)

    def test_short_audio_pause_is_not_sustained_silence(self):
        self.assert_spans("silence", [(2.50, 3.60), (4.95, 6.00)], .003)

    def test_scan_leaves_media_byte_for_byte_unchanged(self):
        self.assertEqual(hashlib.sha256(self.media.read_bytes()).hexdigest(), self.original_hash)

    def test_true_thirteen_frame_tail_uses_selected_video_end_not_longer_audio(self):
        self.assertEqual(self.tail_report_eof["video"]["duration_seconds"], 6.0)
        self.assertEqual(self.tail_report_eof["audio"]["duration_seconds"], 7.0)
        self.assert_spans("black", [(5.48, 6.00)], .002, self.tail_report_eof)

    def test_final_nonblack_frame_closes_twelve_frame_gap_below_threshold(self):
        self.assert_spans("black", [], .002, self.tail_report_closed)

    def test_missing_selected_video_end_never_extends_to_container_end(self):
        log = "lavfi.black_start=5.48\nblack_start:5.48 black_end:5.96 black_duration:0.48"
        self.assertEqual(parse_events(log, 7.0, Profile())["black"], [])
