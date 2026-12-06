from pathlib import Path
import hashlib
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from ymd_preflight.inline_preview import decode_inline_context


VIDEO = Path(__file__).resolve().parents[1] / "examples" / "media" / "synthetic-review.mp4"


class InlineValidationTests(unittest.TestCase):
    def test_invalid_timestamp_and_index_are_rejected_before_decode(self):
        with patch("ymd_preflight.inline_preview._execute") as execute:
            for time in (float("nan"), -0.1, float("inf")):
                with self.subTest(time=time), self.assertRaises(ValueError):
                    decode_inline_context(VIDEO, time, 8, 0)
            for index in (-1, True, "0"):
                with self.subTest(index=index), self.assertRaises(ValueError):
                    decode_inline_context(VIDEO, 4, 8, index)
            execute.assert_not_called()

    def test_partial_frame_and_timeout_issue_are_not_returned_as_valid(self):
        for result in (b"", b"x"):
            with patch("ymd_preflight.inline_preview._execute", return_value=result), \
                    self.assertRaisesRegex(RuntimeError, "complete"):
                decode_inline_context(VIDEO, 4, 8, 0)
        with patch("ymd_preflight.inline_preview._execute", side_effect=subprocess.TimeoutExpired("x", 1)), \
                self.assertRaisesRegex(RuntimeError, "too long"):
            decode_inline_context(VIDEO, 4, 8, 0)


@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required")
class RealInlinePreviewTests(unittest.TestCase):
    def test_bundled_25fps_export_yields_bounded_frames_at_expected_transition(self):
        before = hashlib.sha256(VIDEO.read_bytes()).digest()
        # The fixture turns black at 2 seconds and back to color at 3.2.
        # Start between 25fps frame boundaries, not at the cut or a keyframe.
        clip = decode_inline_context(VIDEO, 5.23, 8, 0)
        self.assertAlmostEqual(clip.start, 2.23)
        self.assertLessEqual(clip.end, 8)
        self.assertAlmostEqual(clip.end, 8, delta=.125)
        self.assertEqual(clip.interval_ms, 125)
        self.assertLessEqual(len(clip.frames), 48)
        header = b"P6\n416 234\n255\n"
        for frame in clip.frames:
            self.assertTrue(frame.startswith(header))
            self.assertEqual(len(frame), len(header) + 416 * 234 * 3)
        self.assertFalse(any(clip.frames[0][len(header):]))
        self.assertTrue(any(clip.frames[10][len(header):]))
        self.assertLess(sum(map(len, clip.frames)), 15_000_000)

        at_start = decode_inline_context(VIDEO, 0, 8, 0)
        self.assertEqual((at_start.start, at_start.end, len(at_start.frames)), (0, 3, 24))
        later = decode_inline_context(VIDEO, 999, 8, 0)
        self.assertAlmostEqual(later.start, 4.85)
        self.assertLessEqual(later.end, 8)
        self.assertEqual(hashlib.sha256(VIDEO.read_bytes()).digest(), before)

    def test_selected_absolute_video_index_is_used(self):
        # Include an audio track first: 0:2 is the second video, not stream v:2.
        with tempfile.TemporaryDirectory() as path:
            video = Path(path) / "multi track.mkv"
            subprocess.run(
                ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "anullsrc",
                 "-f", "lavfi", "-i", "color=red:s=64x96:r=25",
                 "-f", "lavfi", "-i", "color=blue:s=64x96:r=25",
                 "-map", "0:a", "-map", "1:v", "-map", "2:v", "-t", "1",
                 "-c:v", "ffv1", "-c:a", "pcm_s16le", str(video)],
                check=True, timeout=20, capture_output=True,
            )
            def center_rgb(index):
                frame = decode_inline_context(video, .5, None, index).frames[0]
                offset = (117 * 416 + 208) * 3
                body = frame.split(b"\n", 3)[3]
                return body[offset:offset+3]

            red, _, blue = center_rgb(1)
            self.assertGreater(red, 200)
            self.assertLess(blue, 25)
            red, _, blue = center_rgb(2)
            self.assertLess(red, 25)
            self.assertGreater(blue, 200)
