from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from ymd_preflight.core import analyze, sha256_file
from ymd_preflight.review import context_bounds, context_clip, display_finding_detail, findings, preview_frame


class ReviewLogicTests(unittest.TestCase):
    def test_grouped_events_and_cue_time_stay_independent(self):
        report = {
            "events": {
                "black": [{"start": 2, "end": 3.2}],
                "silence": [{"start": 2.005, "end": 3.221}],
                "freeze": [{"start": 2, "end": 3.2}, {"start": 3.2, "end": 5.2}],
            },
            "subtitles": {"issues": [{"message": "Ends too late", "cue": 3,
                                      "start_seconds": 7, "end_seconds": 9}]},
            "checks": [{"id": "freeze_events", "title": "Freezes", "message": "Two", "status": "warn"}],
        }
        result = findings(report)
        self.assertEqual(len(result), 3)
        self.assertEqual(set(result[0].kind.split(" + ")), {"Black", "Silence", "Freeze"})
        self.assertEqual((result[2].start, result[2].cue), (7, 3))
        self.assertEqual(len(report["events"]["freeze"]), 2)
        self.assertIn("Mostly dark", display_finding_detail(result[0]))
        self.assertIn("title", display_finding_detail(result[0]))
        self.assertEqual(result[0].detail, "Review this interval; the edit may be intentional.")
        self.assertEqual(display_finding_detail(result[1]), result[1].detail)

    def test_context_respects_file_boundaries(self):
        self.assertEqual(context_bounds(1, 8), (0, 4))
        self.assertEqual(context_bounds(6, 8), (3, 8))
        self.assertEqual(context_bounds(4, None), (1, 7))
        with self.assertRaises(ValueError):
            context_bounds(float("nan"), 8)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
class RealPreviewTests(unittest.TestCase):
    def test_decoded_frame_and_context_match_real_bundled_media(self):
        root = Path(__file__).resolve().parents[1]
        video = root / "examples" / "media" / "synthetic-review.mp4"
        before = sha256_file(video)
        report = analyze(video, subtitles=video.with_name("captions.srt"))
        selected = report["video"]["stream_index"]
        still1 = preview_frame(video, 1.25, 8, selected)
        still2 = preview_frame(video, 2.5, 8, selected)
        self.assertTrue(still2.startswith(b"\x89PNG"))
        self.assertNotEqual(still1, still2)
        self.assertTrue(any(row.cue == 3 and row.start is not None for row in findings(report)))
        with tempfile.TemporaryDirectory() as directory:
            clip = context_clip(video, Path(directory) / "review.mp4", 2.5, 8,
                                selected, report["audio"]["stream_index"])
            output = subprocess.check_output(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                 "-of", "csv=p=0", str(clip)], timeout=10)
            self.assertAlmostEqual(float(output), 5.5, delta=.12)
        self.assertEqual(sha256_file(video), before)
