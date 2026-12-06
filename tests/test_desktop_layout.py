"""Opt-in real Tk test at the advertised minimum window size."""
import os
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
                        "Timeline timecode", "Back", "Show resolved")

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
