"""Real FFmpeg fixtures for opt-in audio and embedded text tracks."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from ymd_preflight.cli import main
from ymd_preflight.core import AnalysisError, analyze, inspect_streams
from ymd_preflight.subtitles import audit_srt_text


@unittest.skipUnless(shutil.which("ffprobe") and shutil.which("ffmpeg"), "FFmpeg is required")
class MediaUpgrade(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="ymd-track-tests-")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.directory = Path(cls.temp.name)
        cls.caption = cls.directory / "arabic cues.srt"
        cls.caption.write_text(
            "1\n00:00:00,850 --> 00:00:01,100\n"
            "هنا مقطعٌ عربيُ قصيرٌ تُعرض كلمات كثيرة خلال زمنٍ قصير جدًا\n\n"
            "2\n00:00:01,400 --> 00:00:01,850\nتمام\n",
            encoding="utf-8",
        )
        cls.video = cls.directory / "dual track.mp4"
        subprocess.run([
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=128x96:r=25:d=2",
            "-f", "lavfi", "-i", "sine=f=440:r=48000:d=2",
            "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo:d=2",
            "-f", "srt", "-i", str(cls.caption), "-map", "0:v", "-map", "1:a", "-map", "2:a", "-map", "3:s",
            "-metadata:s:a:0", "language=eng", "-metadata:s:a:1", "language=ara",
            "-metadata:s:s:0", "language=ara", "-disposition:a:0", "default",
            "-disposition:a:1", "0", "-c:v", "mpeg4", "-c:a", "aac", "-c:s", "mov_text", str(cls.video),
        ], check=True, capture_output=True, timeout=30)
        cls.hash = hashlib.sha256(cls.video.read_bytes()).hexdigest()

    def test_inventory_and_explicit_silent_track_only(self):
        tracks = inspect_streams(self.video)
        self.assertEqual([(t["index"], t["language"]) for t in tracks["audio"]], [(1, "eng"), (2, "ara")])
        self.assertTrue(tracks["audio"][0]["default"])
        self.assertFalse(tracks["audio"][1]["default"])
        self.assertEqual(tracks["subtitles"][0]["index"], 3)
        self.assertEqual(tracks["subtitles"][0]["codec"], "mov_text")
        self.assertTrue(tracks["subtitles"][0]["supported"])
        primary = analyze(self.video)
        selected = analyze(self.video, audio_stream=2)
        self.assertEqual(primary["audio"]["stream_index"], 1)
        self.assertEqual(selected["audio"]["stream_index"], 2)
        self.assertEqual(selected["audio"]["language"], "ara")
        self.assertFalse(primary["events"]["silence"])
        self.assertTrue(selected["events"]["silence"])
        self.assertEqual(selected["tracks"], tracks)
        self.assertIsNone(primary["subtitles"])

    def test_embedded_arabic_caption_is_audited_at_original_time(self):
        report = analyze(self.video, subtitle_stream=3)
        captions = report["subtitles"]
        self.assertEqual(captions["source"], "embedded")
        self.assertEqual(captions["codec"], "mov_text")
        self.assertEqual(captions["stream_index"], 3)
        self.assertEqual(captions["language"], "ara")
        self.assertEqual(captions["cue_count"], 2)
        issue = next(i for i in captions["issues"] if i["code"] == "srt_high_cps")
        self.assertEqual(issue["cue_position"], 1)
        self.assertAlmostEqual(issue["start_seconds"], .85)
        self.assertAlmostEqual(issue["end_seconds"], 1.10)
        self.assertEqual(hashlib.sha256(self.video.read_bytes()).hexdigest(), self.hash)

    def test_cli_selected_tracks_and_conflicting_srt_choice(self):
        output = self.directory / "selected report"
        with contextlib.redirect_stdout(io.StringIO()):
            rc = main([str(self.video), "--output", str(output), "--fail-on", "never",
                       "--audio-stream", "2", "--subtitle-stream", "3"])
        self.assertEqual(rc, 0)
        data = json.loads((output / "report.json").read_text("utf-8"))
        self.assertEqual(data["audio"]["stream_index"], 2)
        self.assertEqual(data["subtitles"]["stream_index"], 3)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as err:
            main([str(self.video), "--output", str(output), "--srt", str(self.caption),
                  "--subtitle-stream", "3"])
        self.assertEqual(err.exception.code, 2)

    def test_invalid_indexes_explicitly_rejected(self):
        with self.assertRaisesRegex(AnalysisError, r"#3 is not an? audio"):
            analyze(self.video, audio_stream=3)
        with self.assertRaisesRegex(AnalysisError, r"#2 is not a subtitle"):
            analyze(self.video, subtitle_stream=2)
        with self.assertRaisesRegex(AnalysisError, "non-negative"):
            analyze(self.video, audio_stream=-1)
        with self.assertRaisesRegex(AnalysisError, "not both"):
            analyze(self.video, subtitles=self.caption, subtitle_stream=3)

    def test_subrip_in_mkv_is_also_supported(self):
        mkv = self.directory / "embedded subrip.mkv"
        subprocess.run([
            "ffmpeg", "-v", "error", "-i", str(self.video), "-i", str(self.caption),
            "-map", "0:v:0", "-map", "0:a:0", "-map", "1:s:0", "-c", "copy", str(mkv),
        ], check=True, capture_output=True, timeout=30)
        report = analyze(mkv, subtitle_stream=2)
        self.assertEqual(report["subtitles"]["codec"], "subrip")
        self.assertEqual(report["subtitles"]["cue_count"], 2)
        self.assertTrue(report["subtitles"]["issues"])


class BitmapAndCueInventory(unittest.TestCase):
    def test_unsupported_bitmap_reported_and_cannot_be_scanned(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "sample.mkv"
            path.write_bytes(b"simulated container")
            probe = {"streams": [{"index": 3, "codec_type": "subtitle", "codec_name": "hdmv_pgs_subtitle"}]}
            with patch("ymd_preflight.core.probe_media", return_value=probe):
                entry = inspect_streams(path)["subtitles"][0]
                self.assertFalse(entry["supported"])
                with self.assertRaisesRegex(AnalysisError, "bitmap captions need OCR"):
                    analyze(path, subtitle_stream=3)

    def test_repeated_cue_numbers_are_labeled_by_block_ordinal(self):
        data = audit_srt_text(
            "2\n00:00:00,000 --> 00:00:00,150\nAn excessive reading rate\n\n"
            "2\n00:00:00,100 --> 00:00:00,200\nAnother excessive reading rate\n",
            "Sample", 1.0,
        )
        self.assertEqual([i["cue_position"] for i in data["issues"] if i["code"] == "srt_high_cps"], [1, 2])
        self.assertEqual(next(i for i in data["issues"] if i["code"] == "srt_overlap")["cue_position"], 2)
