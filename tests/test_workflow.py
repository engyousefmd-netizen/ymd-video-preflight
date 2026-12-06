from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from ymd_preflight.workflow import compare_reports, prepare_batch, read_report


def report():
    return {
        "schema_version": "1.0",
        "tool": {"name": "YMD Video Preflight", "version": "0.1.0"},
        "profile": {"name": "general", "black_min_seconds": 0.4},
        "analysis": {"full_scan": True, "engine_versions": {"ffmpeg": "ffmpeg V", "ffprobe": "ffprobe V"}},
        "source": {"duration_seconds": 15.0, "name": "export.mp4"},
        "video": {"stream_index": 0, "duration_seconds": 15.0},
        "audio": {"stream_index": 1},
        "events": {"black": [], "freeze": [], "silence": []},
        "subtitles": None,
        "checks": [],
    }


def event(start, end):
    return {"start": start, "end": end, "duration": end - start}


def check(identifier, status):
    return {"id": identifier, "status": status, "title": identifier.title(), "message": status}


def issue(cue, code, start, end):
    return {"cue": cue, "code": code, "message": "Review caption.", "start_seconds": start, "end_seconds": end}


class ComparisonTests(unittest.TestCase):
    def test_fixed_new_remaining_and_audio_aggregation(self):
        before, after = report(), report()
        before["events"]["black"] = [event(1, 2), event(10, 11)]
        after["events"]["black"] = [event(1.02, 2.02)]
        after["events"]["silence"] = [event(6, 7)]
        before["checks"] = [check("black_events", "warn"), check("resolution", "warn")]
        after["checks"] = [check("black_events", "warn"), check("resolution", "pass"), check("loudness", "warn")]
        result = compare_reports(before, after, unchanged_cut=True)
        self.assertEqual([a.kind for a in result.fixed], ["black", "check"])
        self.assertEqual([(a.kind, a.start) for a in result.remaining], [("black", 1.02)])
        self.assertEqual([a.kind for a in result.new], ["silence", "check"])

    def test_matching_with_ambiguous_edges_is_one_to_one(self):
        a, b = report(), report()
        # A naive nearest-match would take the only candidate for the second old alert.
        a["events"]["black"] = [event(1.00, 2.00), event(1.10, 2.10), event(4, 5), event(4, 5)]
        b["events"]["black"] = [event(1.04, 2.04), event(0.93, 1.93), event(4, 5)]
        result = compare_reports(a, b, unchanged_cut=True, tolerance_seconds=0.08)
        self.assertEqual(len(result.remaining), 3)
        self.assertEqual([alert.start for alert in result.fixed], [4])
        self.assertFalse(result.new)

    def test_overlap_is_not_a_match_if_end_changed(self):
        a, b = report(), report()
        a["events"]["freeze"] = [event(3, 6)]
        b["events"]["freeze"] = [event(3, 4)]
        result = compare_reports(a, b, unchanged_cut=True)
        self.assertEqual(len(result.fixed), 1)
        self.assertEqual(len(result.new), 1)
        self.assertFalse(result.remaining)

    def test_subtitle_comparison_uses_code_and_timing_instead_of_shifted_cue_number(self):
        a, b = report(), report()
        a["subtitles"] = {"issues": [issue(3, "srt_overlap", 1, 2)]}
        b["subtitles"] = {"issues": [issue(8, "srt_overlap", 1.01, 2), issue(3, "srt_overlap", 6, 8)]}
        result = compare_reports(a, b, unchanged_cut=True)
        self.assertFalse(result.fixed)
        self.assertEqual(len(result.remaining), 1)
        self.assertIn("Cue 8", result.remaining[0].label)
        self.assertEqual([alert.start for alert in result.new], [6])

    def test_requires_explicit_affirmation(self):
        for value in (False, 1, "true", None):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "Confirm"):
                compare_reports(report(), report(), unchanged_cut=value)

    def test_rejects_partial_reconfigured_and_retimed_scans(self):
        pairs = [
            ("scan incomplete", lambda r: r["analysis"].update(full_scan=False)),
            ("different profile", lambda r: r["profile"].update(black_min_seconds=.7)),
            ("different engine", lambda r: r["analysis"]["engine_versions"].update(ffmpeg="different")),
            ("different audio", lambda r: r["audio"].update(stream_index=2)),
            ("no audio", lambda r: r.update(audio=None)),
            ("different total duration", lambda r: r["source"].update(duration_seconds=12.0)),
            ("different picture duration", lambda r: r["video"].update(duration_seconds=12.0)),
            ("added SRT coverage", lambda r: r.update(subtitles={"issues": []})),
            ("bad stream", lambda r: r.update(audio={"stream_index": True})),
            ("changed source during scan", lambda r: r.update(checks=[check("source_changed", "fail")])),
            ("decode failure", lambda r: r.update(checks=[check("decode_integrity", "fail")])),
            ("unknown duration", lambda r: r["source"].update(duration_seconds=None)),
        ]
        for label, customize in pairs:
            with self.subTest(label=label):
                a = report()
                b = deepcopy(a)
                customize(b)
                with self.assertRaises(ValueError):
                    compare_reports(a, b, unchanged_cut=True)

    def test_readability_mode_is_part_of_comparison_coverage(self):
        old, new = report(), report()
        old["subtitles"], new["subtitles"] = {"issues": []}, {"issues": []}
        new["profile"]["subtitle_count_mode"] = "codepoints"
        compare_reports(old, new, unchanged_cut=True)
        new["profile"]["subtitle_count_mode"] = "ignore-combining-marks"
        with self.assertRaisesRegex(ValueError, "same subtitle character-count"):
            compare_reports(old, new, unchanged_cut=True)
        old["subtitles"] = new["subtitles"] = None
        compare_reports(old, new, unchanged_cut=True)

    def test_rejects_unavailable_captions_and_embedded_vs_external(self):
        a, b = report(), report()
        a["subtitles"] = {"issues": [], "stream_index": 4}
        b["subtitles"] = {"issues": []}
        with self.assertRaisesRegex(ValueError, "coverage"):
            compare_reports(a, b, unchanged_cut=True)
        a["subtitles"] = {"issues": [{"code": "srt_file_missing"}]}
        with self.assertRaisesRegex(ValueError, "incomplete"):
            compare_reports(a, b, unchanged_cut=True)

    def test_read_report_rejects_bad_json_nonobject_and_directory(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            candidate = root / "report.json"
            candidate.write_text(json.dumps(report()), encoding="utf-8-sig")
            self.assertEqual(read_report(candidate), report())
            for data in ("{}", "[]", "invalid"):
                candidate.write_text(data, encoding="utf-8")
                if data == "{}":
                    self.assertEqual(read_report(candidate), {})
                else:
                    with self.assertRaises(ValueError):
                        read_report(candidate)
            with self.assertRaises(ValueError):
                read_report(root)


class BatchTests(unittest.TestCase):
    def test_same_stem_isolated_mapping_invalid_does_not_break_rest(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            first, second = root / "first", root / "second"
            first.mkdir()
            second.mkdir()
            a, b = first / "video.mp4", second / "video.mp4"
            srt_a, srt_b = first / "video.srt", second / "VIDEO.SRT"
            for path in (a, b, srt_a, srt_b):
                path.write_bytes(b"not modified")
            existing = root / "out" / "report-video-existing"
            existing.mkdir(parents=True)
            old = existing / "report.json"
            old.write_text("existing report", encoding="utf-8")
            rows = prepare_batch([a, root / "absent.mp4", b, a], root / "out")
            self.assertEqual([row.error is None for row in rows], [True, False, True, False])
            self.assertEqual((rows[0].subtitles, rows[2].subtitles), (srt_a.resolve(), srt_b.resolve()))
            self.assertNotEqual(rows[0].output, rows[2].output)
            for row in (rows[0], rows[2]):
                self.assertTrue(row.output.is_dir())
                self.assertFalse(list(row.output.iterdir()))
                self.assertEqual(row.video.read_bytes(), b"not modified")
            self.assertEqual(old.read_text(encoding="utf-8"), "existing report")

    def test_ambiguous_same_stem_srt_is_not_guessed(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            video = root / "video.mov"
            video.touch()
            (root / "video.srt").touch()
            (root / "VIDEO.SRT").touch()
            if len([p for p in root.iterdir() if p.suffix.casefold() == ".srt"]) != 2:
                self.skipTest("Filesystem does not permit case-only duplicate filenames")
            row, = prepare_batch([video], root / "out")
            self.assertIsNone(row.error)
            self.assertIsNone(row.subtitles)
            self.assertIn("Multiple", row.warning)

    def test_destination_that_is_a_file_does_not_overwrite_it(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            video, destination = root / "file.mp4", root / "output"
            video.touch()
            destination.write_bytes(b"original")
            with self.assertRaises((OSError, ValueError)):
                prepare_batch([video], destination)
            self.assertEqual(destination.read_bytes(), b"original")


class WorkflowFixtureTests(unittest.TestCase):
    def test_actual_batch_skips_failed_file_and_compares_corrected_caption_report(self):
        import shutil
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("FFmpeg and FFprobe required")
        from ymd_preflight.cli import write_reports
        from ymd_preflight.core import AnalysisError, analyze
        sample = Path(__file__).resolve().parents[1] / "examples" / "media"
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            bad = root / "bad.mp4"
            bad.write_text("Not media.", encoding="utf-8")
            before_path, after_path = root / "before.mp4", root / "after.mp4"
            for video in (before_path, after_path):
                shutil.copyfile(sample / "synthetic-review.mp4", video)
            shutil.copyfile(sample / "captions.srt", before_path.with_suffix(".srt"))
            after_path.with_suffix(".srt").write_text(
                "1\n00:00:00,500 --> 00:00:02,000\nShort caption.\n", encoding="utf-8",
            )
            stored, failed = [], []
            for row in prepare_batch([before_path, bad, after_path], root / "reports"):
                try:
                    outcome = analyze(row.video, subtitles=row.subtitles)
                    write_reports(outcome, row.output, "en", protected_paths=(row.video,))
                    stored.append(read_report(row.output / "report.json"))
                except AnalysisError:
                    failed.append(row.video.name)
            self.assertEqual(failed, ["bad.mp4"])
            self.assertEqual(len(stored), 2)
            result = compare_reports(*stored, unchanged_cut=True)
            self.assertTrue(result.fixed)
            self.assertTrue(all(a.kind == "subtitles" for a in result.fixed))
            self.assertFalse(result.new)
