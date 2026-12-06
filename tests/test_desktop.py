"""Display-independent launcher checks; end-to-end clicks are verified separately."""
from pathlib import Path
import os
import sys
import tempfile
from unittest.mock import patch
import unittest

try:
    import tkinter
except ImportError:
    tkinter = None

if tkinter is not None:
    from scripts.desktop import finding_markers, format_time, save_html_copy, scan_command, scan_incomplete_reason
    from scripts.portable_entry import _choose_engine_path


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


    def test_save_copies_bytes_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source, dest = root / "report.html", root / "deliverable.html"
            source.write_text("<html>تقرير</html>", encoding="utf-8")
            save_html_copy(source, dest)
            self.assertEqual(dest.read_bytes(), source.read_bytes())
            dest.write_bytes(b"must survive")
            with self.assertRaises(FileExistsError):
                save_html_copy(source, dest)
            self.assertEqual(dest.read_bytes(), b"must survive")
            with self.assertRaises(ValueError):
                save_html_copy(source, root / "not-a-report.exe")

    def test_failed_copy_does_not_leave_a_partial_report(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source, dest = root / "report.html", root / "deliverable.html"
            source.write_bytes(b"source report")

            def fail(original, output):
                output.write(b"partial bytes")
                raise OSError("write failed")

            with patch("scripts.desktop.shutil.copyfileobj", side_effect=fail):
                with self.assertRaisesRegex(OSError, "write failed"):
                    save_html_copy(source, dest)
            self.assertFalse(dest.exists())
            self.assertEqual(source.read_bytes(), b"source report")


    def test_missing_engine_pair_does_not_change_process_path(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            bin_dir = root / "bin"
            bin_dir.mkdir()
            suffix = ".exe" if os.name == "nt" else ""
            with patch.dict(os.environ, {"PATH": "original-path"}):
                ffmpeg = bin_dir / ("ffmpeg" + suffix)
                ffmpeg.touch()
                ffmpeg.chmod(0o755)
                self.assertFalse(_choose_engine_path(root))
                self.assertEqual(os.environ["PATH"], "original-path")
                ffprobe = bin_dir / ("ffprobe" + suffix)
                ffprobe.touch()
                ffprobe.chmod(0o755)
                self.assertTrue(_choose_engine_path(root))
                self.assertTrue(_choose_engine_path(bin_dir))
                self.assertEqual(os.environ["PATH"].split(os.pathsep), [str(bin_dir.resolve()), "original-path"])
