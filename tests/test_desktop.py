"""Display-independent launcher checks; end-to-end clicks are verified separately."""
from pathlib import Path
import sys
import unittest

try:
    import tkinter
except ImportError:
    tkinter = None

if tkinter is not None:
    from scripts.desktop import finding_markers, format_time, scan_command, scan_incomplete_reason


@unittest.skipIf(tkinter is None, "optional Tkinter is not installed")
class DesktopCommandTests(unittest.TestCase):
    def test_paths_with_spaces_or_arabic_are_separate_arguments(self):
        video = Path("فيديو test clip.mp4")
        captions = Path("captions & review.srt")
        destination = Path("output to review")
        args = scan_command(video, captions, "vertical-social", "ar", destination)
        self.assertEqual(args[:4], [sys.executable, "-m", "ymd_preflight", str(video)])
        self.assertEqual(args[args.index("--output") + 1], str(destination))
        self.assertEqual(args[args.index("--srt") + 1], str(captions))
        self.assertEqual(args[args.index("--language") + 1], "ar")
        self.assertEqual(args[args.index("--fail-on") + 1], "never")

    def test_no_srt_argument_when_none_was_selected(self):
        self.assertNotIn("--srt", scan_command(Path("video.mp4"), None, "general", "en", Path("out")))

    def test_clip_times_do_not_roll_over_after_an_hour(self):
        self.assertEqual(format_time(3600.125), "60:00.125")


    def test_timeline_groups_overlapping_marks_without_losing_rows(self):
        marks = finding_markers([("last", 10), ("first", 0), ("cue", .5), ("middle", 5)], 10, 124)
        self.assertEqual(marks, [(12, ["first", "cue"]), (62, ["middle"]), (112, ["last"])])

    def test_timeline_excludes_untimed_and_outside_picture_findings(self):
        rows = [("format", None), ("late audio", 11), ("bad", float("nan")), ("earlier", -.5), ("cut", 7)]
        self.assertEqual(finding_markers(rows, 10, 124), [(82, ["cut"])])
        self.assertEqual(finding_markers(rows, None, 124), [])
        self.assertEqual(finding_markers(rows, float("inf"), 124), [])
        self.assertEqual(finding_markers(rows, 10, 30), [])


    def test_cli_mode_only_when_editor_enables_it(self):
        args = (Path("video.mp4"), Path("captions.srt"), "general", "ar", Path("out"))
        self.assertNotIn("--subtitle-count-mode", scan_command(*args))
        actual = scan_command(*args, subtitle_count_mode="ignore-combining-marks")
        self.assertEqual(actual[actual.index("--subtitle-count-mode") + 1], "ignore-combining-marks")


    def test_decode_time_limit_is_optional_and_passed_as_a_separate_argument(self):
        args = (Path("video.mp4"), None, "general", "en", Path("out"))
        self.assertNotIn("--timeout", scan_command(*args))
        actual = scan_command(*args, timeout_seconds=900)
        self.assertEqual(actual[actual.index("--timeout") + 1], "900")

    def test_timeout_reason_is_not_a_generic_empty_result(self):
        self.assertIn("Open results", scan_incomplete_reason({"analysis": {"warnings": []}}))
        timeout = scan_incomplete_reason({"analysis": {"warnings": ["Analysis exceeded its 300-second timeout."]}})
        self.assertIn("300-second timeout", timeout)
        self.assertIn("Advanced options", timeout)
        integrity = scan_incomplete_reason({"analysis": {"warnings": ["Decoder stopped."]}})
        self.assertEqual(integrity, "Decoder stopped.")
