from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from ymd_preflight.core import sha256_file
from ymd_preflight.review import preview_frame, preview_frame_timed


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
class DecodedFrameClockTests(unittest.TestCase):
    source = Path(__file__).resolve().parents[1] / "examples" / "media" / "synthetic-review.mp4"

    def test_cfr_seek_reports_actual_picture_time_and_does_not_modify_source(self):
        signature = sha256_file(self.source), self.source.stat().st_mtime_ns
        result = preview_frame_timed(self.source, 1.700, 8, 0)
        self.assertEqual(result.requested_seconds, 1.700)
        self.assertAlmostEqual(result.actual_seconds, 1.720, places=6)
        self.assertEqual(result.image, preview_frame(self.source, 1.720, 8, 0))
        self.assertNotEqual(result.image, preview_frame(self.source, 1.680, 8, 0))
        self.assertEqual((sha256_file(self.source), self.source.stat().st_mtime_ns), signature)

    def test_decoded_black_picture_is_black_at_its_reported_time(self):
        result = preview_frame_timed(self.source, 2.500, 8, 0)
        self.assertAlmostEqual(result.actual_seconds, 2.520, places=6)
        result_rgb = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", "pipe:0", "-vf", "scale=1:1", "-frames:v", "1",
             "-pix_fmt", "rgb24", "-c:v", "rawvideo", "-threads", "1", "-f", "rawvideo", "pipe:1"],
            input=result.image, capture_output=True, check=True, timeout=10,
        ).stdout
        self.assertEqual(len(result_rgb), 3)
        self.assertLessEqual(max(result_rgb), 8)

    def test_nonzero_container_origin_subtracted_exactly_once(self):
        with tempfile.TemporaryDirectory() as directory:
            shifted = Path(directory) / "shifted.mp4"
            subprocess.run(
                ["ffmpeg", "-v", "error", "-nostdin", "-i", str(self.source), "-map", "0:v:0", "-c", "copy",
                 "-output_ts_offset", "10", str(shifted)], capture_output=True, check=True, timeout=10,
            )
            start = subprocess.check_output(
                ["ffprobe", "-v", "error", "-show_entries", "format=start_time", "-of", "csv=p=0",
                 str(shifted)], timeout=10,
            )
            self.assertAlmostEqual(float(start), 10.0, delta=.05)
            before = sha256_file(shifted)
            result = preview_frame_timed(shifted, 1.700, 8, 0)
            self.assertAlmostEqual(result.actual_seconds, 1.720, places=6)
            self.assertEqual(result.image, preview_frame(self.source, 1.720, 8, 0))
            self.assertEqual(sha256_file(shifted), before)

    def test_missing_origin_keeps_image_but_does_not_assert_time(self):
        with patch("ymd_preflight.review._format_start_time", return_value=None):
            result = preview_frame_timed(self.source, 1.700, 8, 0)
        self.assertTrue(result.image.startswith(b"\x89PNG"))
        self.assertIsNone(result.actual_seconds)
