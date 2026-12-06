"""Opt-in real Tk test at the advertised minimum window size."""
import os
from pathlib import Path
import shutil
import tempfile
import time
import unittest
from unittest.mock import patch


@unittest.skipUnless(os.environ.get("YMD_GUI_TEST") == "1", "requires a real or virtual display")
class DesktopLayoutTests(unittest.TestCase):
    def test_controls_and_picture_fit_during_review_and_playback(self):
        import tkinter as tk
        from tkinter import ttk

        from scripts.desktop import Desktop

        self.assertIsNotNone(shutil.which("ffmpeg"))
        self.assertIsNotNone(shutil.which("ffprobe"))
        with tempfile.TemporaryDirectory() as storage, patch.dict(
            os.environ, {"LOCALAPPDATA": storage, "XDG_DATA_HOME": storage}
        ):
            root = tk.Tk()
            self.addCleanup(root.destroy)
            app = Desktop(root)
            root.geometry("830x590+0+0")
            root.update()
            app.try_sample()

            def until(check, seconds=15):
                end = time.monotonic() + seconds
                while time.monotonic() < end:
                    root.update()
                    if check():
                        return
                    time.sleep(0.03)
                self.fail("Timed out waiting for the real UI")

            until(lambda: app.process is None and app.report_data)
            app.review()
            win = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
            self.addCleanup(lambda: app.review_windows and app.review_windows[0]())
            root.update()

            def walk(parent):
                for child in parent.winfo_children():
                    yield child
                    yield from walk(child)

            def wording(widget):
                try:
                    return widget.cget("text")
                except tk.TclError:
                    return ""

            def button(label):
                return next(w for w in walk(win) if wording(w) == label)

            controls = ("Preview ±3s", "With audio", "Copy time", "Open full HTML report",
                        "Save HTML…", "Timeline timecode", "Back", "Show resolved")

            def assert_fit(names):
                root.update_idletasks()
                review_choice = next(w for w in walk(win) if isinstance(w, ttk.Combobox))
                for widget in [*(button(n) for n in names), review_choice]:
                    self.assertTrue(widget.winfo_ismapped())
                    self.assertGreaterEqual(widget.winfo_height(), 21, wording(widget))
                    self.assertGreaterEqual(widget.winfo_width(), 60, wording(widget))
                    self.assertLessEqual(widget.winfo_x() + widget.winfo_width(), widget.master.winfo_width() + 1)
                for widget in walk(win):
                    photo = getattr(widget, "image", None)
                    if photo is not None:
                        self.assertLessEqual(photo.width(), widget.winfo_width())
                        self.assertLessEqual(photo.height(), widget.winfo_height())

            assert_fit(controls)
            rows = next(w for w in walk(win) if isinstance(w, ttk.Treeview))
            self.assertLessEqual(sum(rows.column(k, "width") for k in rows["columns"]), rows.winfo_width())
            first = next(r for r in rows.get_children() if "cue 2" in rows.set(r, "location"))
            dark = next(r for r in rows.get_children() if "Black" in rows.set(r, "kind"))
            rows.selection_set(dark)
            until(lambda: any("Mostly dark under the selected threshold" in wording(w) for w in walk(win)))
            rows.selection_set(first)
            until(lambda: any("Decoded frame:" in wording(w) and "Captions:" in wording(w) for w in walk(win)))
            assert_fit(controls)
            # In headless Xvfb this gives the review window desktop focus,
            # without needing to click on the list or any preview control.
            rows.focus_force()
            root.update()
            self.assertIs(win.focus_get(), rows)
            rows.focus(first)
            rows.event_generate("<KeyPress-Down>")
            until(lambda: rows.selection() and rows.selection()[0] != first)
            rows.event_generate("<KeyPress-Up>")
            until(lambda: rows.selection() == (first,))
            until(lambda: str(button("Preview ±3s").cget("state")) == "normal")
            rows.event_generate("<KeyPress-Return>")
            until(lambda: any(wording(w) == "Pause" for w in walk(win)))
            assert_fit(controls + ("Pause", "Back to frame"))
            position = next(w for w in walk(win) if wording(w).startswith("Visual preview (silent)"))
            self.assertGreaterEqual(position.winfo_width(), position.winfo_reqwidth())
            self.assertGreaterEqual(position.winfo_rooty(),
                                    button("Back to frame").winfo_rooty() + button("Back to frame").winfo_height())
            win.geometry("1160x710+0+0")
            root.update()
            assert_fit(controls + ("Pause", "Back to frame"))
            rows.event_generate("<KeyPress-Return>")
            until(lambda: any(wording(w) == "Play" and w.winfo_ismapped() for w in walk(win)))
            self.assertTrue(button("Back to frame").winfo_ismapped())
            rows.event_generate("<KeyPress-Escape>")
            until(lambda: not button("Back to frame").winfo_ismapped())
            self.assertEqual(rows.selection(), (first,))
            self.assertEqual(rows.set(first, "decision"), "Open")
            untimed = next(r for r in rows.get_children() if rows.set(r, "location") == "—")
            rows.focus(untimed)
            rows.selection_set(untimed)
            until(lambda: str(button("Preview ±3s").cget("state")) == "disabled")
            rows.event_generate("<KeyPress-Return>")
            root.update()
            self.assertFalse(button("Back to frame").winfo_ismapped())
            self.assertEqual(rows.set(untimed, "decision"), "Open")
            destination = Path(storage) / "independent.html"
            with patch("scripts.desktop.filedialog.asksaveasfilename", return_value=str(destination)):
                button("Save HTML…").invoke()
            self.assertEqual(destination.read_bytes(), app.report.read_bytes())
            for close in list(app.review_windows):
                close()
            self.assertIn(b"<!doctype html>", destination.read_bytes().lower())


    def test_editor_can_choose_count_rule_for_own_external_captions(self):
        import tkinter as tk
        from tkinter import ttk

        from scripts.desktop import Desktop, SAMPLE
        from ymd_preflight.report import render_html

        with tempfile.TemporaryDirectory() as storage, patch.dict(
            os.environ, {"LOCALAPPDATA": storage, "XDG_DATA_HOME": storage}
        ):
            root = tk.Tk()
            self.addCleanup(root.destroy)
            app = Desktop(root)
            srt = Path(storage) / "عربي.srt"
            srt.write_text("1\n00:00:00,000 --> 00:00:00,800\nمُرَاجَعَةُ الفِيدْيُو\n", encoding="utf-8")
            app.set_video(SAMPLE / "synthetic-review.mp4")
            with patch("scripts.desktop.filedialog.askopenfilename", return_value=str(srt)):
                app.pick(True)

            def until(check, deadline=15):
                end = time.monotonic() + deadline
                while time.monotonic() < end:
                    root.update()
                    result = check()
                    if result:
                        return result
                    time.sleep(.025)
                self.fail("Timed out waiting for the real UI")

            def walk(parent):
                for child in parent.winfo_children():
                    yield child
                    yield from walk(child)

            def scan():
                app.report_data = None
                app.run()
                return until(lambda: app.report_data if app.process is None else None)

            before = scan()
            self.assertEqual(before["profile"]["subtitle_count_mode"], "codepoints")
            self.assertIn("srt_high_cps", [i["code"] for i in before["subtitles"]["issues"]])

            app.choose_tracks()
            checkbox = until(lambda: next((w for w in walk(root) if isinstance(w, ttk.Checkbutton)
                                          and "Ignore attached marks" in w.cget("text")), None))
            checkbox.invoke()
            apply = next(w for w in walk(root) if isinstance(w, tk.Button) and
                         w.cget("text") == "Use selected tracks")
            apply.invoke()
            after = scan()
            self.assertEqual(after["profile"]["subtitle_count_mode"], "ignore-combining-marks")
            self.assertEqual(after["subtitles"]["issues"], [])
            self.assertEqual(after["events"], before["events"])
            self.assertTrue(srt.is_file())
            self.assertIn("Attached nonspacing marks excluded", render_html(after, "en"))
            self.assertIn("من غير عدّ علامات التشكيل المركّبة", render_html(after, "ar"))


    def test_budget_choice_reaches_the_real_scan_command(self):
        import tkinter as tk
        from tkinter import ttk

        from scripts import desktop

        with tempfile.TemporaryDirectory() as storage, patch.dict(
            os.environ, {"LOCALAPPDATA": storage, "XDG_DATA_HOME": storage}
        ):
            root = tk.Tk()
            self.addCleanup(root.destroy)
            app = desktop.Desktop(root)
            app.toggle_advanced()
            app.limit_button.invoke()
            root.update()
            dialog = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
            body = dialog.winfo_children()[0]
            limit = next(w for w in body.winfo_children() if isinstance(w, ttk.Combobox))
            self.assertEqual(limit.get(), "5 minutes (default)")
            limit.set("15 minutes")
            apply = next(w for w in body.winfo_children() if isinstance(w, tk.Button))
            apply.invoke()
            self.assertIn("15 min limit", app.track_status.cget("text"))
            with patch("scripts.desktop.scan_command", wraps=desktop.scan_command) as command:
                app.try_sample()
                end = time.monotonic() + 15
                while app.process is not None and time.monotonic() < end:
                    root.update()
                    time.sleep(.025)
                self.assertEqual(command.call_args.kwargs["timeout_seconds"], 900)
            self.assertTrue(app.report_data["analysis"]["full_scan"])


    def test_first_run_recovers_from_missing_engines_and_runs_sample(self):
        import tkinter as tk
        from tkinter import ttk

        from scripts import portable_entry
        from scripts.desktop import Desktop

        original = {name: shutil.which(name) for name in ("ffmpeg", "ffprobe")}
        self.assertTrue(all(original.values()))
        make_root = tk.Tk
        with tempfile.TemporaryDirectory() as storage:
            parent = Path(storage)
            empty = parent / "empty"
            empty.mkdir()
            bin_dir = parent / "chosen build" / "bin"
            bin_dir.mkdir(parents=True)
            for name, target in original.items():
                (bin_dir / name).symlink_to(target)
            errors = []
            observed = []

            def wizard_root():
                root = make_root()

                def walk(parent):
                    for child in parent.winfo_children():
                        yield child
                        yield from walk(child)

                def run():
                    try:
                        choose = next(w for w in walk(root) if isinstance(w, ttk.Button)
                                      and w.cget("text") == "Choose FFmpeg folder…")
                        label = next(w for w in walk(root) if isinstance(w, ttk.Label) and w.cget("textvariable"))
                        observed.append(label.cget("text"))
                        choose.invoke()
                        observed.append(label.cget("text"))
                        choose.invoke()
                    except Exception as exc:
                        errors.append(exc)
                        root.destroy()

                root.after(40, run)
                root.after(5000, lambda: root.winfo_exists() and root.destroy())
                return root

            with patch.dict(os.environ, {"PATH": str(empty), "XDG_DATA_HOME": storage, "LOCALAPPDATA": storage}):
                self.assertEqual(portable_entry._missing_engines(), ["ffmpeg", "ffprobe"])
                with patch("tkinter.Tk", side_effect=wizard_root), patch(
                    "tkinter.filedialog.askdirectory", side_effect=[str(empty), str(bin_dir.parent)]
                ):
                    self.assertTrue(portable_entry._first_run_setup(["ffmpeg", "ffprobe"]))
                self.assertFalse(errors, errors)
                self.assertIn("Missing: ffmpeg, ffprobe", observed[0])
                self.assertIn("needs both FFmpeg and FFprobe", observed[1])
                self.assertEqual(portable_entry._missing_engines(), [])
                root = make_root()
                self.addCleanup(root.destroy)
                app = Desktop(root)
                app.try_sample()
                deadline = time.monotonic() + 15
                while app.process is not None and time.monotonic() < deadline:
                    root.update()
                    time.sleep(.025)
                self.assertTrue(app.report_data["analysis"]["full_scan"])
