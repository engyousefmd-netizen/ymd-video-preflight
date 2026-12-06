from fractions import Fraction
from pathlib import Path
import tempfile
import unittest

from ymd_preflight.review import Finding, findings
from ymd_preflight.review_state import DecisionStore, timeline_timecode


class SubtitleGroupingTests(unittest.TestCase):
    def test_group_related_reasons_and_keep_reused_number_separate(self):
        issues = [
            {"cue": 4, "cue_position": 2, "start_seconds": 3.5, "end_seconds": 4,
             "message": "Line too long"},
            {"cue": 4, "cue_position": 2, "start_seconds": 3.5, "end_seconds": 4,
             "message": "Reading speed exceeds target"},
            {"cue": 4, "cue_position": 2, "message": "Invalid cue number"},
            {"cue": 4, "cue_position": 5, "start_seconds": 8.2, "end_seconds": 9,
             "message": "Past end of video"},
            {"cue": None, "message": "File advisory"},
        ]
        report = {"events": {}, "subtitles": {"file": "captions.srt", "issues": issues}, "checks": []}
        result = findings(report)
        self.assertEqual(len(result), 3)
        self.assertEqual((result[0].cue, result[0].start, result[0].end), (4, 3.5, 4))
        self.assertEqual(result[0].detail.splitlines(), [
            "Line too long", "Reading speed exceeds target", "Invalid cue number",
        ])
        self.assertEqual((result[1].cue, result[1].start), (4, 8.2))
        self.assertNotEqual(result[1].identity, result[0].identity)
        self.assertEqual(result[2].detail, "File advisory")
        self.assertEqual(len(issues), 5)

    def test_old_reports_group_same_number_and_time_only(self):
        report = {"events": {}, "checks": [], "subtitles": {"issues": [
            {"cue": 2, "start_seconds": start, "end_seconds": start + 1, "message": message}
            for start, message in [(4, "A"), (1, "B"), (1, "C"), (1, "C")]
        ]}}
        result = findings(report)
        self.assertEqual([(r.start, r.detail) for r in result], [(1, "B\nC"), (4, "A")])


class ReviewDecisionTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.report = self.root / "report.html"
        self.report.write_text("untouched report", encoding="utf-8")
        self.digest = "c" * 64
        self.row_a = Finding("Captions", "Too fast", 2, 2.5, 5, "caption:1")
        self.row_b = Finding("Captions", "Too fast", 2, 2.5, 5, "caption:2")

    def test_roundtrip_and_reopen_preserve_original_report(self):
        store = DecisionStore(self.report, self.digest)
        self.assertEqual(store.get(self.row_a), "open")
        store.set(self.row_a, "intentional")
        store.set(self.row_b, "fixed")
        reread = DecisionStore(self.report, self.digest)
        self.assertEqual(reread.get(self.row_a), "intentional")
        self.assertEqual(reread.get(self.row_b), "fixed")
        reread.set(self.row_a, "open")
        third = DecisionStore(self.report, self.digest)
        self.assertEqual(third.get(self.row_a), "open")
        self.assertEqual(third.get(self.row_b), "fixed")
        self.assertEqual(self.report.read_text(encoding="utf-8"), "untouched report")

    def test_changes_in_reason_or_source_are_not_inherited(self):
        settings = self.root / "settings"
        store = DecisionStore(self.report, self.digest, state_dir=settings)
        store.set(self.row_a, "intentional")
        next_scan = DecisionStore(self.root / "other/report.html", self.digest, state_dir=settings)
        self.assertEqual(next_scan.get(self.row_a), "intentional")
        self.assertEqual(next_scan.get(Finding("Captions", "Different reason", 2, 2.5, 5, "caption:1")), "open")
        other_media = DecisionStore(self.report, "a" * 64, state_dir=settings)
        self.assertEqual(other_media.get(self.row_a), "open")

    def test_invalid_status_and_invalid_file_do_not_overwrite(self):
        store = DecisionStore(self.report, self.digest)
        with self.assertRaises(ValueError):
            store.set(self.row_a, "unknown")
        self.assertFalse(store.path.exists())
        store.path.write_text("{", encoding="utf-8")
        with self.assertRaises(ValueError):
            store.set(self.row_a, "fixed")
        self.assertEqual(store.path.read_text(encoding="utf-8"), "{")

    def test_stale_instance_updates_merge_different_findings(self):
        store = DecisionStore(self.report, self.digest)
        another = DecisionStore(self.report, self.digest)
        store.set(self.row_a, "fixed")
        another.set(self.row_b, "intentional")
        self.assertEqual(another.get(self.row_a), "fixed")
        self.assertEqual(another.get(self.row_b), "intentional")


class NonDropTimecodeTests(unittest.TestCase):
    def test_offset_and_precision(self):
        self.assertEqual(timeline_timecode("1.48", "01:00:00:00", "25"), "01:00:01:12")
        self.assertEqual(timeline_timecode(Fraction(1001, 30000), "00:00:00:00", "29.97"), "00:00:00:01")
        self.assertEqual(timeline_timecode("60", "00:00:00:00", "30000/1001"), "00:00:59:28")
        self.assertEqual(timeline_timecode("1/24", "00:59:59:23", "24"), "01:00:00:00")
        self.assertEqual(timeline_timecode("1/25", "23:59:59:24", 25), "00:00:00:00")
        self.assertEqual(timeline_timecode(0, "00:00:00:119", 120), "00:00:00:119")

    def test_invalid_inputs_and_drop_frame(self):
        for seconds, start, fps in [
            (-1, "00:00:00:00", "25"), (float("nan"), "00:00:00:00", "25"),
            (0, "00:00:00;00", "29.97"), (0, "00:00:00:25", "25"),
            (0, "00:70:00:00", "25"), (0, "00:00:00:00", "1/0"),
            (0, "00:00:00:00", "10000"), (0, "00:00:00:00", "0"),
        ]:
            with self.subTest(seconds=seconds, start=start, fps=fps), self.assertRaises(ValueError):
                timeline_timecode(seconds, start, fps)
