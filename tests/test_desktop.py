"""Display-independent launcher checks; end-to-end clicks are verified separately."""
from pathlib import Path
import sys
import unittest

try:
    import tkinter
except ImportError:
    tkinter = None

if tkinter is not None:
    from scripts.desktop import format_time, scan_command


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
