"""A small graphical launcher for the local YMD Preflight scanner."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import base64
import json
import math
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import webbrowser

if __package__ in (None, ""):  # Also runnable directly from a source checkout.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ymd_preflight import __version__
from ymd_preflight.core import inspect_streams
from ymd_preflight.review_state import DecisionStore, timeline_timecode
from ymd_preflight.workflow import compare_reports, prepare_batch, read_report
from ymd_preflight.inline_preview import decode_inline_context
from ymd_preflight.review import (clamp_time, context_clip, display_finding_detail, findings,
                                  preview_frame_timed, source_signature)


ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
SAMPLE = ROOT / "examples" / "media"
BG, PANEL, INK, SUB, ACCENT = "#14201f", "#223331", "#f2f7f4", "#c6d2ce", "#d6edab"
SCAN_LIMITS = {"5 minutes (default)": 300, "15 minutes": 900, "30 minutes": 1800}
PROFILES = {
    "General": "general",
    "Vertical (9:16)": "vertical-social",
    "Landscape (16:9)": "landscape",
    "Square (1:1)": "square",
}


def format_time(seconds: float) -> str:
    total = round(seconds * 1000)
    mins, remainder = divmod(total, 60_000)
    return f"{mins:02d}:{remainder // 1000:02d}.{remainder % 1000:03d}"


def finding_markers(timed_rows, duration, width, *, pad=12, spacing=12):
    """Group nearby finding starts without inventing times for untimed alerts."""
    span = width - 2 * pad
    if not duration or not math.isfinite(duration) or duration <= 0 or span < spacing:
        return []
    valid = sorted(((seconds, item) for item, seconds in timed_rows
                    if seconds is not None and math.isfinite(seconds) and 0 <= seconds <= duration),
                   key=lambda pair: pair[0])
    markers = []
    for seconds, item in valid:
        x = pad + round(span * (seconds / duration))
        if markers and x - markers[-1][0] < spacing:
            markers[-1][1].append(item)
        else:
            markers.append((x, [item]))
    return markers


def scan_command(video: Path, captions: Path | None, profile: str,
                 language: str, output: Path, *, audio_stream: int | None = None,
                 subtitle_stream: int | None = None,
                 subtitle_count_mode: str = "codepoints",
                 timeout_seconds: float = 300) -> list[str]:
    entry = [sys.executable, "--cli"] if getattr(sys, "frozen", False) else [sys.executable, "-m", "ymd_preflight"]
    command = entry + [str(video), "--output", str(output),
               "--profile", profile, "--language", language, "--fail-on", "never"]
    if captions is not None:
        command.extend(["--srt", str(captions)])
    if audio_stream is not None:
        command.extend(["--audio-stream", str(audio_stream)])
    if subtitle_stream is not None:
        command.extend(["--subtitle-stream", str(subtitle_stream)])
    if subtitle_count_mode != "codepoints":
        command.extend(["--subtitle-count-mode", subtitle_count_mode])
    if timeout_seconds != 300:
        command.extend(["--timeout", str(timeout_seconds)])
    return command


def scan_incomplete_reason(report: dict) -> str:
    warnings = (report.get("analysis") or {}).get("warnings") or ()
    lines = [warning for warning in warnings if isinstance(warning, str) and warning.strip()]
    if not lines:
        return "Open results for the recorded checks."
    last = lines[-1].strip()
    if "second timeout" in last:
        return last + " Choose a longer limit under Advanced options."
    return last


def track_label(track: dict) -> str:
    return " · ".join(str(x) for x in (f"#{track['index']}", track.get("language"), track.get("title"),
                                       track.get("codec"), "default" if track.get("default") else None) if x)


def save_html_copy(source: Path, destination: Path) -> None:
    """Export the existing self-contained report, never replacing another file."""
    if destination.suffix.lower() not in (".html", ".htm"):
        raise ValueError("Choose a file ending in .html.")
    created = None
    try:
        with source.open("rb") as original, destination.open("xb") as copy:
            created = os.fstat(copy.fileno())
            shutil.copyfileobj(original, copy)
    except OSError:
        if created is not None:
            try:
                if os.path.samestat(created, destination.lstat()):
                    destination.unlink()
            except OSError:
                pass
        raise


def state_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))) / "ymd-preflight" / "review"


class Desktop:
    def __init__(self, window: tk.Tk):
        self.root = window
        self.root.title("YMD Video Preflight")
        self.root.geometry("1150x670")
        self.root.minsize(830, 590)
        self.root.configure(bg=BG)
        self.video: Path | None = None
        self.captions: Path | None = None
        self.report: Path | None = None
        self.report_data: dict | None = None
        self.scan_source: Path | None = None
        self.scan_signature: tuple[int, int, int, int] | None = None
        self.scan_log: Path | None = None
        self.process: subprocess.Popen | None = None
        self.output_log = None
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.font = "DejaVu Sans"
        self.container = tk.Frame(window, bg=BG)
        self.container.pack(fill="both", expand=True, padx=50, pady=35)
        self.inputs = []
        self.audio_choice = None
        self.subtitle_choice = None
        self.subtitle_count_mode = "codepoints"
        self.scan_timeout_seconds = 300
        self.batch_busy = False
        self.review_windows = []
        self.build()

    def label(self, parent, text: str, size=16, *, color=INK, bold=False, bg=BG):
        return tk.Label(parent, text=text, fg=color, bg=bg, anchor="w", justify="left",
                        font=(self.font, size, "bold" if bold else "normal"))

    def button(self, parent, text, action, *, primary=False):
        return tk.Button(parent, text=text, command=action, cursor="hand2", relief="flat",
                         bg=ACCENT if primary else PANEL, fg=BG if primary else INK,
                         activebackground="#e6f3d2", activeforeground=BG,
                         disabledforeground="#889b92", font=(self.font, 15, "bold"),
                         padx=19, pady=10, borderwidth=0)

    def build(self):
        c = self.container
        self.label(c, f"YMD  /  LOCAL VIDEO QC  ·  v{__version__}", 12, color=ACCENT, bold=True).pack(anchor="w")
        self.label(c, "Video Preflight", 34, bold=True).pack(anchor="w", pady=(5, 4))
        self.label(c, "Choose an export to check it locally before delivery.", color=SUB).pack(anchor="w")
        form = tk.Frame(c, bg=BG)
        form.pack(fill="x", pady=(21, 10))
        form.grid_columnconfigure(1, weight=1)
        self.video_name = self.make_file_row(form, "Video", 0, "Choose video", lambda: self.pick(False))
        self.track_status = self.label(c, "General profile  ·  Default audio  ·  No captions selected", 11, color=SUB)
        self.track_status.pack(anchor="w", pady=(0, 8))

        actions = tk.Frame(c, bg=BG)
        actions.pack(fill="x", pady=(3, 10))
        self.run_button = self.button(actions, "Run checks", self.run, primary=True)
        self.run_button.pack(side="left")
        self.run_button.configure(state="disabled")
        self.review_button = self.button(actions, "View results", self.review)
        self.review_button.pack(side="left", padx=10)
        self.review_button.configure(state="disabled")
        sample_button = ttk.Button(actions, text="Try included sample", command=self.try_sample)
        sample_button.pack(side="left", ipady=8)
        self.inputs.append(sample_button)

        secondary = tk.Frame(c, bg=BG)
        secondary.pack(fill="x", pady=(0, 6))
        self.advanced_btn = ttk.Button(secondary, text="Advanced options", command=self.toggle_advanced)
        self.advanced_btn.pack(side="left", ipady=6)
        self.batch_button = ttk.Button(secondary, text="Batch queue", command=self.batch)
        self.batch_button.pack(side="left", padx=7, ipady=6)
        self.compare_button = ttk.Button(secondary, text="Compare reports", command=self.compare)
        self.compare_button.pack(side="left", ipady=6)
        self.inputs.extend((self.advanced_btn, self.batch_button, self.compare_button))
        self.status = self.label(c, "No uploads. Your source stays unchanged.", 14, color=SUB)
        self.status.pack(fill="x", pady=(5, 0))
        self.status.bind("<Configure>", lambda event: self.status.configure(wraplength=max(250, event.width - 4)))

        self.advanced = tk.LabelFrame(c, text="Optional scan settings", bg=BG, fg=SUB,
                                       padx=12, pady=4, font=(self.font, 11))
        af = tk.Frame(self.advanced, bg=BG)
        af.pack(fill="x")
        af.grid_columnconfigure(1, weight=1)
        self.srt_name = self.make_file_row(af, "SRT captions", 0, "Choose SRT", lambda: self.pick(True))
        self.srt_name.configure(text="Optional")
        options = tk.Frame(self.advanced, bg=BG)
        options.pack(fill="x", pady=(4, 7))
        self.label(options, "Profile", 12, bold=True).pack(side="left", padx=(0, 8))
        self.profile = ttk.Combobox(options, values=list(PROFILES), state="readonly", width=17)
        self.profile.set("General")
        self.profile.pack(side="left", padx=(0, 14), ipady=5)
        self.profile.bind("<<ComboboxSelected>>", lambda _event: self.refresh_tracks())
        self.label(options, "Report", 12, bold=True).pack(side="left", padx=(0, 8))
        self.language = ttk.Combobox(options, values=("English", "Arabic"), state="readonly", width=10)
        self.language.set("English")
        self.language.pack(side="left", ipady=5)
        self.track_button = ttk.Button(options, text="Audio / captions", command=self.choose_tracks)
        self.track_button.pack(side="left", padx=12, ipady=6)
        self.inputs.append(self.track_button)
        self.limit_button = ttk.Button(options, text="Scan time limit", command=self.choose_scan_limit)
        self.limit_button.pack(side="left", ipady=6)
        self.inputs.append(self.limit_button)

    def choose_scan_limit(self):
        dialog = tk.Toplevel(self.root, bg=BG)
        dialog.title("Full scan time limit")
        dialog.transient(self.root)
        body = tk.Frame(dialog, bg=BG, padx=20, pady=16)
        body.pack(fill="both", expand=True)
        self.label(body, "Full scan time limit", 16, bold=True).pack(anchor="w")
        tk.Label(body, text="Maximum decoding time per video, not the expected duration. "
                            "Longer limits are useful for large or difficult exports.",
                 justify="left", wraplength=400, bg=BG, fg=SUB,
                 font=(self.font, 11)).pack(anchor="w", pady=(6, 9))
        limit = ttk.Combobox(body, values=list(SCAN_LIMITS), state="readonly", width=22)
        limit.set(next((name for name, value in SCAN_LIMITS.items() if value == self.scan_timeout_seconds),
                       next(iter(SCAN_LIMITS))))
        limit.pack(anchor="w")

        def apply():
            self.scan_timeout_seconds = SCAN_LIMITS[limit.get()]
            self.refresh_tracks()
            dialog.destroy()

        self.button(body, "Use time limit", apply, primary=True).pack(anchor="w", pady=(12, 0))
        dialog.grab_set()
        limit.focus_set()

    def toggle_advanced(self):
        if self.advanced.winfo_manager():
            self.advanced.pack_forget()
            self.advanced_btn.configure(text="Advanced options")
        else:
            self.advanced.pack(fill="x", pady=6, before=self.status)
            self.advanced_btn.configure(text="Hide advanced")

    def try_sample(self):
        if self.process is not None or self.batch_busy:
            return
        sample, srt = SAMPLE / "synthetic-review.mp4", SAMPLE / "captions.srt"
        if not sample.is_file() or not srt.is_file():
            messagebox.showerror("Sample unavailable", "Download the complete source ZIP or portable build.", parent=self.root)
            return
        self.set_video(sample)
        self.captions = srt
        self.srt_name.configure(text=srt.name, fg=INK)
        self.refresh_tracks()
        self.run()

    def set_video(self, path: Path):
        self.video = path
        self.captions = None
        self.audio_choice = self.subtitle_choice = None
        self.video_name.configure(text=path.name, fg=INK)
        self.srt_name.configure(text="Optional", fg=SUB)
        self.run_button.configure(state="normal")
        self.review_button.configure(state="disabled")
        self.refresh_tracks()
        self.status.configure(text="Ready to run local checks.", fg=SUB)

    def make_file_row(self, parent, title, row, button, action):
        self.label(parent, title, 15, bold=True).grid(row=row, column=0, sticky="w", padx=(0, 22), pady=7)
        value = self.label(parent, "Not selected" if row == 0 else "Optional", bg=PANEL, color=SUB)
        value.grid(row=row, column=1, sticky="ew", ipady=10, ipadx=12, pady=7)
        control = self.button(parent, button, action)
        control.grid(row=row, column=2, sticky="ew", padx=(14, 0), pady=7)
        self.inputs.append(control)
        return value

    def pick(self, subtitle: bool):
        dialog = ("SRT captions", "*.srt") if subtitle else ("Video files", "*.mp4 *.mov *.mkv *.webm *.avi *.m4v")
        folder = (self.video.parent if self.video else SAMPLE) if SAMPLE.is_dir() else Path.home()
        file = filedialog.askopenfilename(parent=self.root, title="Choose SRT captions" if subtitle else "Choose a video",
                                          initialdir=folder, filetypes=[dialog, ("All files", "*")])
        if not file:
            return
        if subtitle:
            self.captions = Path(file)
            self.subtitle_choice = None
            self.srt_name.configure(text=self.captions.name, fg=INK)
        else:
            self.set_video(Path(file))
        self.review_button.configure(state="disabled")
        self.refresh_tracks()
        self.status.configure(text="Ready to run local checks.")

    def run(self):
        if self.process is not None or self.batch_busy:
            return
        if not self.video:
            self.status.configure(text="Choose a video before running the checks.", fg="#ffc578")
            return
        try:
            self.scan_source = self.video
            self.scan_signature = source_signature(self.video)
            target = Path(tempfile.mkdtemp(prefix="ymd-preflight-"))
            self.report = target / "report.html"
            self.scan_log = target / "scan.log"
            lang = "ar" if self.language.get() == "Arabic" else "en"
            self.output_log = tempfile.TemporaryFile()
            self.process = subprocess.Popen(
                scan_command(self.video, self.captions, PROFILES[self.profile.get()], lang, target,
                             audio_stream=self.audio_choice, subtitle_stream=self.subtitle_choice,
                             subtitle_count_mode=self.subtitle_count_mode,
                             timeout_seconds=self.scan_timeout_seconds),
                cwd=ROOT, stdin=subprocess.DEVNULL, stdout=self.output_log, stderr=subprocess.STDOUT,
                env={**os.environ, "YMD_PORTABLE_LOG": str(self.scan_log)},
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError as exc:
            if self.output_log is not None:
                self.output_log.close()
                self.output_log = None
            self.status.configure(text=str(exc), fg="#ffc578")
            return
        for widget in [*self.inputs, self.profile, self.language]:
            widget.configure(state="disabled")
        self.run_button.configure(state="disabled")
        self.review_button.configure(state="disabled")
        self.status.configure(text=f"Scanning locally: {self.video.name}", fg=ACCENT)
        self.root.after(180, self.poll)

    def poll(self):
        if self.process is None or self.report is None:
            return
        code = self.process.poll()
        if code is None:
            self.root.after(180, self.poll)
            return
        self.output_log.seek(0)
        output = self.output_log.read(50_000).decode(errors="replace")
        self.output_log.close()
        self.output_log = None
        if not output.strip() and self.scan_log and self.scan_log.is_file():
            with self.scan_log.open("rb") as fp:
                output = fp.read(50_000).decode(errors="replace")
        self.process = None
        self.run_button.configure(state="normal")
        for widget in self.inputs:
            widget.configure(state="normal")
        for widget in (self.profile, self.language):
            widget.configure(state="readonly")
        try:
            self.report_data = json.loads(self.report.with_suffix(".json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.report_data = None
        if self.report_data:
            self.review_button.configure(state="normal")
            counts = self.report_data["summary"]["counts"]
            status = "Scan incomplete" if code else "Scan finished"
            scanned = f"{status}  |  {counts['warn']} review notes  ·  {counts['fail']} failed"
            if code:
                scanned += "\n" + scan_incomplete_reason(self.report_data)
            self.status.configure(text=scanned, fg="#ffc578" if code or counts["warn"] or counts["fail"] else ACCENT)
        else:
            self.status.configure(text="Scan did not produce a report.", fg="#ffc578")
            messagebox.showerror("Preflight did not finish", output or f"Process returned {code}.")

    def refresh_tracks(self):
        aud = "Default audio" if self.audio_choice is None else f"Audio track #{self.audio_choice}"
        sub = (self.captions.name if self.captions else
               "No captions selected" if self.subtitle_choice is None else f"Embedded text track #{self.subtitle_choice}")
        count = "  ·  Attached marks not counted" if self.subtitle_count_mode != "codepoints" else ""
        budget = f"  ·  {self.scan_timeout_seconds // 60} min limit" if self.scan_timeout_seconds != 300 else ""
        self.track_status.configure(text=f"{self.profile.get()} profile  ·  {aud}  ·  {sub}{count}{budget}")

    def choose_tracks(self):
        if not self.video:
            self.status.configure(text="Choose a video first.", fg="#ffc578")
            return
        chosen_source = self.video
        dialog = tk.Toplevel(self.root, bg=BG)
        dialog.title("Audio and subtitle tracks")
        dialog.transient(self.root)
        body = tk.Frame(dialog, bg=BG, padx=24, pady=21)
        body.pack(fill="both", expand=True)
        title = self.label(body, "Reading tracks…", 15, bold=True)
        title.pack(anchor="w")
        pool = ThreadPoolExecutor(max_workers=1)
        future = pool.submit(inspect_streams, chosen_source)
        dialog.grab_set()

        def poll():
            if not dialog.winfo_exists():
                return
            if not future.done():
                dialog.after(80, poll)
                return
            try:
                tracks = future.result()
            except Exception as exc:
                title.configure(text=str(exc))
                self.button(body, "Close", dialog.destroy).pack(anchor="w", pady=10)
                return
            title.configure(text="Choose what to check")
            audios = {"Automatic / default": None}
            audios.update({track_label(t): t["index"] for t in tracks["audio"]})
            subs = {"No embedded subtitles": None}
            subs.update({track_label(t): t["index"] for t in tracks["subtitles"] if t["supported"]})
            unavailable = [track_label(t) for t in tracks["subtitles"] if not t["supported"]]
            for label in ("Audio stream", "Text subtitles"):
                self.label(body, label, 12, color=SUB).pack(anchor="w", pady=(10, 0))
                items, current = (audios, self.audio_choice) if label == "Audio stream" else (subs, self.subtitle_choice)
                combo = ttk.Combobox(body, values=list(items), width=48, state="readonly")
                combo.set(next((key for key, value in items.items() if value == current), next(iter(items))))
                combo.pack(fill="x")
                if label == "Audio stream":
                    audio_box = combo
                else:
                    subtitle_box = combo
            note = ("Selecting embedded captions replaces the external SRT selection. "
                    "Bitmap subtitle tracks aren't text checks.")
            if unavailable:
                note += "\nNot supported: " + ", ".join(unavailable)
            tk.Label(body, text=note, bg=BG, fg=SUB, wraplength=470, justify="left").pack(anchor="w", pady=8)

            ignore_marks = tk.BooleanVar(master=dialog, value=self.subtitle_count_mode == "ignore-combining-marks")
            ttk.Checkbutton(body, text="Ignore attached marks in length / reading speed", variable=ignore_marks).pack(anchor="w")
            self.label(body, "Applies to external SRT and embedded text, not their timing.", 10, color=SUB).pack(anchor="w")

            def apply():
                self.subtitle_count_mode = "ignore-combining-marks" if ignore_marks.get() else "codepoints"
                self.audio_choice = audios[audio_box.get()]
                self.subtitle_choice = subs[subtitle_box.get()]
                if self.subtitle_choice is not None:
                    self.captions = None
                    self.srt_name.configure(text=f"Embedded text track #{self.subtitle_choice}", fg=INK)
                elif self.captions is None:
                    self.srt_name.configure(text="Optional", fg=SUB)
                self.review_button.configure(state="disabled")
                self.refresh_tracks()
                dialog.destroy()

            self.button(body, "Use selected tracks", apply, primary=True).pack(anchor="w", pady=(6, 0))

        pool.shutdown(wait=False)
        dialog.after(80, poll)

    def compare(self):
        pick = {"filetypes": [("YMD JSON report", "*.json")], "parent": self.root}
        before = filedialog.askopenfilename(title="Choose the earlier report", **pick)
        if not before:
            return
        after = filedialog.askopenfilename(title="Choose the newer report", **pick)
        if not after:
            return
        if not messagebox.askyesno("Same edit and timeline?", "Only compare the same cut and timing.\n"
                                   "Did both exports use the same timeline with no trims, inserts or timing changes?",
                                   parent=self.root, default="no"):
            return
        try:
            comparison = compare_reports(read_report(Path(before)), read_report(Path(after)), unchanged_cut=True)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Reports cannot be compared", str(exc), parent=self.root)
            return
        dialog = tk.Toplevel(self.root, bg=BG)
        dialog.title("Compare two reviews")
        dialog.geometry("850x540")
        body = tk.Frame(dialog, bg=BG, padx=22, pady=15)
        body.pack(fill="both", expand=True)
        self.label(body, "Comparison for the same cut", 19, bold=True).pack(anchor="w")
        self.label(body, "No longer flagged is not approval. Verify the export before delivery.", 11, color=SUB).pack(anchor="w", pady=5)
        view = ttk.Treeview(body, columns=("result", "finding", "time"), show="headings")
        for key, title, width in (("result", "Status", 170), ("finding", "Finding", 440), ("time", "Export time", 130)):
            view.heading(key, text=title, anchor="w")
            view.column(key, width=width, anchor="w")
        for label, entries in (("No longer flagged", comparison.fixed), ("Still flagged", comparison.remaining), ("New finding", comparison.new)):
            for entry in entries:
                at = "—" if entry.start is None else format_time(entry.start)
                view.insert("", "end", values=(label, entry.label, at))
        if not view.get_children():
            view.insert("", "end", values=("No comparable flags", "—", "—"))
        scroll = ttk.Scrollbar(body, orient="vertical", command=view.yview)
        view.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        view.pack(fill="both", expand=True)

    def batch(self):
        files = filedialog.askopenfilenames(parent=self.root, title="Choose exports for the queue",
                                            filetypes=[("Video files", "*.mp4 *.mov *.mkv *.webm *.avi *.m4v"), ("All files", "*")])
        if not files:
            return
        if len(files) > 100:
            messagebox.showerror("Batch queue", "Choose up to 100 exports per queue.", parent=self.root)
            return
        folder = filedialog.askdirectory(parent=self.root, title="Choose where to save the batch reports")
        if not folder:
            return
        try:
            batch_root = Path(tempfile.mkdtemp(prefix="YMD-batch-", dir=folder))
            entries = list(prepare_batch([Path(f) for f in files], batch_root))
        except (OSError, ValueError) as exc:
            messagebox.showerror("Batch queue", str(exc), parent=self.root)
            return
        profile = PROFILES[self.profile.get()]
        lang = "ar" if self.language.get() == "Arabic" else "en"
        subtitle_count_mode = self.subtitle_count_mode
        timeout_seconds = self.scan_timeout_seconds
        dialog = tk.Toplevel(self.root, bg=BG)
        dialog.title("Batch queue")
        dialog.geometry("895x510")
        body = tk.Frame(dialog, bg=BG, padx=23, pady=17)
        body.pack(fill="both", expand=True)
        title = self.label(body, f"Queue · {len(entries)} exports", 19, bold=True)
        title.pack(anchor="w")
        scope = "Uses default audio and matching external SRT. Double-click a completed result."
        if subtitle_count_mode != "codepoints":
            scope += "\nCaption length does not count attached marks."
        if timeout_seconds != 300:
            scope += f"  ·  {timeout_seconds // 60} min decoding limit per video."
        self.label(body, scope, 11, color=SUB).pack(anchor="w", pady=7)
        box = tk.Frame(body)
        box.pack(fill="both", expand=True)
        view = ttk.Treeview(box, columns=("video", "status", "captions"), show="headings")
        for key, wording, width in (("video", "Export", 375), ("status", "Status", 205), ("captions", "Captions / note", 235)):
            view.heading(key, text=wording, anchor="w")
            view.column(key, width=width, anchor="w")
        scroll = ttk.Scrollbar(box, orient="vertical", command=view.yview)
        view.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        view.pack(fill="both", expand=True)
        items = [view.insert("", "end", values=(e.video.name, "Queued",
                e.warning or (e.subtitles.name if e.subtitles else "—"))) for e in entries]
        signatures = {}
        retryable = set()
        busy_here = {"active": True}
        self.batch_busy = True
        self.batch_button.configure(state="disabled")
        self.run_button.configure(state="disabled")
        pool = ThreadPoolExecutor(max_workers=1)

        def scan(entry, decode_budget):
            if entry.error:
                return "Skipped: " + entry.error, None
            try:
                signature = source_signature(entry.video)
                entry.output.mkdir(parents=True, exist_ok=True)
                run = subprocess.run(scan_command(entry.video, entry.subtitles, profile, lang, entry.output,
                                                  subtitle_count_mode=subtitle_count_mode, timeout_seconds=decode_budget),
                                     cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True, timeout=decode_budget + 70,
                                     env={**os.environ, "YMD_PORTABLE_LOG": str(entry.output / "scan.log")},
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if source_signature(entry.video) != signature:
                    return "Source changed; rescan", None
                report_json = entry.output / "report.json"
                if run.returncode and not report_json.is_file():
                    log = run.stderr or run.stdout
                    if not log and (entry.output / "scan.log").is_file():
                        with (entry.output / "scan.log").open("rb") as fp:
                            log = fp.read(50_000)
                    lines = [row.strip() for row in log.decode("utf-8", "replace").splitlines() if row.strip()]
                    reason = (lines[-1] if lines else f"scanner exit {run.returncode}").removeprefix("YMD Preflight: ")
                    return "Not scanned: " + reason, None
                data = read_report(report_json)
                counts = data["summary"]["counts"]
                if run.returncode:
                    return "Incomplete: " + scan_incomplete_reason(data), signature
                return f"{counts['warn']} review · {counts['fail']} failed", signature
            except subprocess.TimeoutExpired:
                return f"Not scanned: queue worker exceeded its {decode_budget + 70:g}-second limit.", None
            except (OSError, ValueError) as exc:
                why = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
                return "Not scanned: " + why, None

        def open_result(_event=None):
            selected = view.selection()
            if not selected or selected[0] not in signatures:
                return
            entry = entries[items.index(selected[0])]
            try:
                data = read_report(entry.output / "report.json")
            except (OSError, ValueError) as exc:
                messagebox.showerror("Report unavailable", str(exc), parent=dialog)
                return
            old = self.report_data, self.report, self.scan_source, self.scan_signature
            self.report_data, self.report, self.scan_source, self.scan_signature = (
                data, entry.output / "report.html", entry.video, signatures[selected[0]])
            try:
                self.review()
            finally:
                self.report_data, self.report, self.scan_source, self.scan_signature = old

        view.bind("<Double-1>", open_result)

        details = tk.Label(body, text="Select an export to see the complete status.", fg=INK, bg=PANEL,
                           justify="left", anchor="w", wraplength=800, padx=9, pady=9)
        details.pack(fill="x", pady=(7, 0))
        details.bind("<Configure>", lambda event: details.configure(wraplength=max(250, event.width-22)))

        def selected_details(_event=None):
            selected = view.selection()
            retry_button.configure(state="normal" if selected and not self.batch_busy and selected[0] in retryable else "disabled")
            if selected:
                item = selected[0]
                full = view.set(item, "status")
                caption = view.set(item, "captions")
                note = "" if caption == "—" else f"\nCaptions: {caption}"
                details.configure(text=full + note)

        def set_busy(active):
            busy_here["active"] = active
            self.batch_busy = active
            self.batch_button.configure(state="disabled" if active else "normal")
            self.run_button.configure(state="disabled" if active or not self.video else "normal")
            selected_details()

        def queue_title():
            title.configure(text=f"Queue finished · {len(signatures)}/{len(entries)} reports")

        def scan_one(index, on_finish, *, decode_budget=timeout_seconds):
            item, entry = items[index], entries[index]
            view.set(item, "status", "Scanning…")
            view.see(item)
            selected_details()
            future = pool.submit(scan, entry, decode_budget)

            def poll():
                if not future.done():
                    dialog.after(100, poll)
                    return
                try:
                    summary, signature = future.result()
                except Exception as exc:
                    summary, signature = f"Error: {type(exc).__name__}", None
                view.set(item, "status", summary)
                if signature:
                    signatures[item] = signature
                else:
                    signatures.pop(item, None)
                if not signature or summary.startswith("Incomplete"):
                    retryable.add(item)
                else:
                    retryable.discard(item)
                selected_details()
                on_finish()

            dialog.after(100, poll)

        def next_entry(index):
            if index == len(items):
                set_busy(False)
                queue_title()
                return
            scan_one(index, lambda: next_entry(index + 1))

        def retry_selected():
            selected = view.selection()
            if self.batch_busy or not selected or selected[0] not in retryable:
                return
            index = items.index(selected[0])
            try:
                item = prepare_batch([entries[index].video], batch_root)[0]
            except (OSError, ValueError) as exc:
                details.configure(text=str(exc))
                return
            entries[index] = item
            view.set(selected[0], "captions", item.warning or (item.subtitles.name if item.subtitles else "—"))
            set_busy(True)

            def done():
                set_busy(False)
                queue_title()

            scan_one(index, done, decode_budget=self.scan_timeout_seconds)

        def close_batch():
            if busy_here["active"]:
                messagebox.showinfo("Batch running", "Wait for the queue to finish before closing.", parent=dialog)
                return
            pool.shutdown(wait=False, cancel_futures=True)
            if close_batch in self.review_windows:
                self.review_windows.remove(close_batch)
            dialog.destroy()

        buttons = tk.Frame(body, bg=BG)
        buttons.pack(fill="x", pady=(8, 0))
        self.button(buttons, "Open selected result", open_result).pack(side="left")
        retry_button = self.button(buttons, "Retry selected", retry_selected)
        retry_button.pack(side="left", padx=8)
        retry_button.configure(state="disabled")
        view.bind("<<TreeviewSelect>>", selected_details)
        dialog.protocol("WM_DELETE_WINDOW", close_batch)
        self.review_windows.append(close_batch)
        next_entry(0)

    def review(self):
        if not self.report_data or not self.report or not self.scan_source:
            return
        report = self.report_data
        report_path = self.report
        source_path, signature = self.scan_source, self.scan_signature
        try:
            decisions = DecisionStore(report_path, report["source"]["sha256"], state_dir=state_dir())
        except (OSError, ValueError) as exc:
            messagebox.showwarning("Review decisions unavailable", str(exc), parent=self.root)
            decisions = None
        decision_names = {"open": "Open", "intentional": "Intentional", "fixed": "Fixed"}
        decision_ids = {label: key for key, label in decision_names.items()}
        timeline = {"start": None, "fps": None}
        video = report.get("video") or {}
        audio = report.get("audio") or {}
        # The selected picture may be shorter than the overall container.
        duration = report["source"]["duration_seconds"]
        if video.get("duration_seconds") is not None:
            duration = video["duration_seconds"] + video.get("timeline_start_seconds", 0)
        indexed_video = video.get("stream_index")

        preview = tk.Toplevel(self.root, bg=BG)
        preview.geometry(self.root.winfo_geometry())
        preview.minsize(830, 590)
        preview.title("YMD Video Preflight results")
        box = tk.Frame(preview, bg=BG)
        box.pack(expand=True, fill="both", padx=39, pady=25)
        self.label(box, "RESULTS  /  LOCAL REVIEW", 11, color=ACCENT, bold=True).pack(anchor="w")
        self.label(box, report["source"]["name"], 25, bold=True).pack(anchor="w", pady=(2, 3))
        counts = report["summary"]["counts"]
        scan_state = "Full scan" if report["analysis"]["full_scan"] else "Incomplete scan"
        self.label(box, f"{scan_state}   ·   {counts['warn']} checks to review   ·   {counts['fail']} failed",
                   14, color=SUB).pack(anchor="w", pady=(0, 5))
        track_count = len((report.get("tracks") or {}).get("audio") or ())
        coverage_audio = (f"Audio #{audio['stream_index']} selected ({track_count} available)"
                          if audio.get("stream_index") is not None and track_count else
                          "Audio selected" if audio else "No audio scanned")
        subtitles = report.get("subtitles")
        if not subtitles:
            coverage_subs = "Captions not checked"
        elif any(issue.get("severity") == "fail" for issue in subtitles.get("issues", ())):
            coverage_subs = "Caption check has errors"
        else:
            coverage_subs = (f"Embedded text #{subtitles['stream_index']}" if subtitles.get("source") == "embedded"
                             else "External SRT checked")
        if subtitles and (report.get("profile") or {}).get("subtitle_count_mode") == "ignore-combining-marks":
            coverage_subs += " (attached marks not counted)"
        self.label(box, f"{coverage_audio}   ·   {coverage_subs}   ·   Burned-in captions not checked",
                   11, color=SUB).pack(anchor="w", pady=(0, 10))

        footer = tk.Frame(box, bg=BG)
        footer.pack(side="bottom", fill="x", pady=(8, 0))
        main = tk.Frame(box, bg=BG)
        main.pack(fill="both", expand=True)
        main.grid_columnconfigure(0, weight=1, minsize=285)
        main.grid_columnconfigure(1, weight=1, minsize=315)
        main.grid_rowconfigure(0, weight=1)
        table = tk.Frame(main, bg=BG)
        table.grid(row=0, column=0, sticky="nsew", padx=(0, 13))
        panel = tk.Frame(main, bg=PANEL)
        panel.grid(row=0, column=1, sticky="nsew")
        filter_bar = tk.Frame(table, bg=BG)
        filter_bar.pack(fill="x", pady=(0, 6))
        show_all = tk.BooleanVar(master=preview, value=decisions is None)
        filter_label = self.label(filter_bar, "", 11, color=SUB)
        filter_label.pack(side="left")
        toggle = tk.Checkbutton(filter_bar, text="Show resolved", variable=show_all, bg=BG, fg=INK,
                                activebackground=BG, activeforeground=INK, selectcolor=PANEL,
                                font=(self.font, 10), relief="flat", borderwidth=0)
        toggle.pack(side="right")
        strip = tk.Canvas(table, height=42, bg=PANEL, highlightthickness=0,
                          takefocus=False, cursor="hand2", name="findings_timeline")
        strip.pack(fill="x", pady=(0, 6))
        listing = tk.Frame(table, bg=BG)
        listing.pack(fill="both", expand=True)
        results = ttk.Treeview(listing, show="headings", columns=("kind", "location", "decision"), selectmode="browse")
        style = ttk.Style(preview)
        style.configure("Treeview", font=(self.font, 11), rowheight=29)
        style.configure("Treeview.Heading", font=(self.font, 11, "bold"))
        results.heading("kind", text="Finding", anchor="w")
        results.heading("location", text="Click to jump", anchor="w")
        results.heading("decision", text="Review", anchor="w")
        results.column("decision", width=90, minwidth=65, stretch=False, anchor="w")
        results.column("kind", width=170, minwidth=85, stretch=False, anchor="w")
        results.column("location", width=154, minwidth=95, stretch=False, anchor="w")

        def fit_finding_columns(event):
            available = max(245, event.width - 3)
            location = min(170, max(95, round(available * .34)))
            decision = min(95, max(65, round(available * .22)))
            results.column("kind", width=max(85, available - location - decision))
            results.column("location", width=location)
            results.column("decision", width=decision)

        results.bind("<Configure>", fit_finding_columns)
        rows = {}
        for row in findings(report):
            location = format_time(row.start) if row.start is not None else "—"
            if row.cue is not None:
                location = f"{location} · cue {row.cue}" if row.start is not None else f"Cue {row.cue}"
            try:
                saved = decision_names[decisions.get(row)] if decisions else "Unavailable"
            except (OSError, ValueError):
                saved = "Unavailable"
            rows[results.insert("", "end", values=(row.kind, location, saved))] = row
        empty_row = results.insert("", "end", values=("No open findings", "—"))
        scroll = ttk.Scrollbar(listing, orient="vertical", command=results.yview)
        scroll.pack(side="right", fill="y")
        results.configure(yscrollcommand=scroll.set)
        results.pack(side="left", fill="both", expand=True)

        frame_slot = tk.Frame(panel, bg=PANEL)
        frame_label = tk.Label(frame_slot, bg=PANEL, fg=INK, text="Choose a timed finding to see the frame.",
                               font=(self.font, 12))
        frame_label.place(relwidth=1, relheight=1)
        detail = tk.Label(panel, bg=PANEL, fg=INK, text="", justify="left", anchor="w",
                          font=(self.font, 11), wraplength=440, padx=12, pady=8)
        detail.bind("<Configure>", lambda event: detail.configure(wraplength=max(150, event.width - 25)))
        actions = tk.Frame(panel, bg=PANEL)
        actions.pack(side="bottom", fill="x", padx=10, pady=(2, 9))
        detail.pack(side="bottom", fill="x")
        frame_slot.pack(fill="both", expand=True, pady=(8, 0))
        active = {"time": None, "generation": 0, "pending": None, "player": None, "closed": False,
                  "selection_generation": 0, "frame_result": None, "inline": None, "tick": None,
                  "playing": False, "inline_busy": False, "audio_busy": False, "inline_epoch": 0.0, "inline_index": -1}
        transport = tk.Frame(panel, bg=PANEL)
        position_label = self.label(transport, "", 10, color=SUB, bg=PANEL)
        pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ymd-review")

        def run_decoder(callback, handler, *, frame=False):
            if frame:
                active["generation"] += 1
                generation = active["generation"]
                if active["pending"]:
                    active["pending"].cancel()
            else:
                generation = None

            def verified():
                if source_signature(source_path) != signature:
                    raise RuntimeError("The source changed. Rerun the scan to review the new file.")
                result = callback()
                if source_signature(source_path) != signature:
                    raise RuntimeError("The source changed. Rerun the scan to review the new file.")
                return result

            selection_generation = active["selection_generation"]
            future = pool.submit(verified)
            if frame:
                active["pending"] = future

            def poll():
                if (active["closed"] or selection_generation != active["selection_generation"] or
                        (frame and generation != active["generation"])):
                    return
                if not future.done():
                    preview.after(80, poll)
                    return
                try:
                    handler(future.result())
                except Exception as exc:
                    detail.configure(text=str(exc))
                    if frame:
                        clear_picture("Frame unavailable")
                    active["inline_busy"] = False
                    active["audio_busy"] = False
                    inline_button.configure(state="normal" if active["frame_result"] is not None else "disabled")
                    context_button.configure(state="normal" if active["time"] else "disabled")
            preview.after(80, poll)

        def show_image(data, *, ppm=False):
            if ppm:
                picture = tk.PhotoImage(data=data, format="PPM", master=preview)
            else:
                picture = tk.PhotoImage(data=base64.b64encode(data).decode("ascii"), master=preview)
            frame_label.source_image = picture
            fit_picture()

        def fit_picture(_event=None):
            picture = getattr(frame_label, "source_image", None)
            if picture is None:
                return
            width = max(1, frame_slot.winfo_width() - 8)
            height = max(1, frame_slot.winfo_height() - 8)
            factor = max(1, (picture.width() + width - 1) // width,
                         (picture.height() + height - 1) // height)
            if getattr(frame_label, "render_key", None) == (picture.name, factor):
                return
            frame_label.render_key = (picture.name, factor)
            frame_label.image = picture if factor == 1 else picture.subsample(factor)
            frame_label.configure(text="", image=frame_label.image)

        def clear_picture(message):
            frame_label.source_image = None
            frame_label.image = None
            frame_label.render_key = None
            frame_label.configure(image="", text=message)

        frame_slot.bind("<Configure>", fit_picture)

        def stop_inline():
            active["playing"] = False
            if active["tick"] is not None:
                preview.after_cancel(active["tick"])
                active["tick"] = None
            play_pause.configure(text="Play")

        def hide_transport():
            stop_inline()
            active["inline"] = None
            active["inline_index"] = -1
            active["inline_busy"] = False
            transport.pack_forget()

        def show_frame_result(frame):
            active["frame_result"] = frame
            show_image(frame.image)
            if not active["audio_busy"]:
                inline_button.configure(state="normal")
            prior = detail.cget("text")
            actual = (format_time(frame.actual_seconds)
                      if frame.actual_seconds is not None else "not verified")
            detail.configure(text=f"{prior}\nDecoded frame: {actual}")

        def select(_event=None):
            selected = results.selection()
            row = rows.get(selected[0]) if selected else None
            active["selection_generation"] += 1
            if active["player"] is not None and active["player"].poll() is None:
                active["player"].terminate()
            if active["pending"] is not None:
                active["pending"].cancel()
            hide_transport()
            active["time"] = None
            active["frame_result"] = None
            active["audio_busy"] = False
            copy_button.configure(state="disabled")
            context_button.configure(state="disabled")
            inline_button.configure(state="disabled")
            state = "readonly" if row and decisions else "disabled"
            decision_box.configure(state=state)
            if not row:
                detail.configure(text="")
                clear_picture("Choose an open finding to review.")
                return
            try:
                decision_box.set(decision_names[decisions.get(row)] if decisions else "Unavailable")
            except (OSError, ValueError):
                decision_box.set("Open")
            description = f"{row.kind}: {display_finding_detail(row)}"
            if row.start is None or indexed_video is None:
                active["generation"] += 1
                detail.configure(text=description)
                clear_picture("There is no timed picture for this finding.")
                return
            seek_time = clamp_time(row.start, duration)
            active["time"] = (row.start, seek_time)
            context_button.configure(state="normal")
            copy_button.configure(state="normal")
            label = f"Finding: {format_time(row.start)}"
            if abs(seek_time - row.start) > .001:
                label += f" (seek limited to {format_time(seek_time)})"
            if timeline["start"] is not None:
                label += f" / Timeline {timeline_timecode(row.start, timeline['start'], timeline['fps'])}"
            detail.configure(text=f"{label}  ·  {description}")
            clear_picture("Loading frame…")
            run_decoder(lambda: preview_frame_timed(source_path, seek_time, duration, indexed_video),
                        show_frame_result, frame=True)

        def draw_inline(index):
            clip = active["inline"]
            if clip is None:
                return
            index = min(len(clip.frames) - 1, max(0, int(float(index))))
            if index != active["inline_index"]:
                show_image(clip.frames[index], ppm=True)
                active["inline_index"] = index
            seek_value.set(index)
            position_label.configure(text=f"Visual preview (silent) · {format_time(clip.start + index / clip.fps)}")

        def tick():
            active["tick"] = None
            clip = active["inline"]
            if not active["playing"] or clip is None:
                return
            elapsed = time.monotonic() - active["inline_epoch"]
            index = int(elapsed * clip.fps)
            if index >= len(clip.frames):
                draw_inline(len(clip.frames) - 1)
                stop_inline()
                return
            draw_inline(index)
            active["tick"] = preview.after(max(15, clip.interval_ms // 2), tick)

        def toggle_play():
            clip = active["inline"]
            if clip is None:
                return
            if active["playing"]:
                stop_inline()
                return
            index = int(seek.get())
            if index >= len(clip.frames) - 1:
                index = 0
            active["inline_epoch"] = time.monotonic() - index / clip.fps
            active["playing"] = True
            play_pause.configure(text="Pause")
            tick()

        def scrub(index):
            if active["inline"] is not None:
                stop_inline()
                draw_inline(index)

        def return_to_frame():
            hide_transport()
            frame = active["frame_result"]
            if frame is not None:
                show_image(frame.image)

        def inline_loaded(clip):
            active["inline"] = clip
            active["inline_busy"] = False
            inline_button.configure(state="normal")
            context_button.configure(state="normal")
            seek.configure(to=len(clip.frames) - 1)
            transport.pack(side="bottom", fill="x", padx=10, pady=(0, 6), after=actions)
            draw_inline(0)
            toggle_play()

        def inline():
            if (active["time"] is None or active["frame_result"] is None or
                    active["inline_busy"] or active["audio_busy"]):
                return
            if active["inline"] is not None:
                toggle_play()
                return
            if active["player"] is not None and active["player"].poll() is None:
                active["player"].terminate()
            actual = active["time"][1]
            active["inline_busy"] = True
            inline_button.configure(state="disabled")
            context_button.configure(state="disabled")
            clear_picture("Preparing silent preview…")
            run_decoder(lambda: decode_inline_context(source_path, actual, duration, indexed_video),
                        inline_loaded, frame=True)

        transport_controls = tk.Frame(transport, bg=PANEL)
        transport_controls.pack(fill="x")
        play_pause = ttk.Button(transport_controls, text="Play", command=toggle_play)
        play_pause.pack(side="left")
        seek_value = tk.IntVar(master=preview, value=0)
        seek = tk.Scale(transport_controls, from_=0, to=1, orient="horizontal", showvalue=False, variable=seek_value, command=scrub,
                        borderwidth=0, highlightthickness=0, bg=PANEL)
        seek.pack(side="left", fill="x", expand=True, padx=8)
        ttk.Button(transport_controls, text="Back to frame", command=return_to_frame).pack(side="right")
        position_label.pack(anchor="w", pady=(2, 0))

        def copy():
            if active["time"] is not None:
                preview.clipboard_clear()
                at = active["time"][0]
                value = (timeline_timecode(at, timeline["start"], timeline["fps"])
                         if timeline["start"] is not None else format_time(at))
                preview.clipboard_append(value)
                copy_button.configure(text="Copied")
                preview.after(900, lambda: copy_button.configure(text="Copy time"))

        def play_clip(path):
            active["audio_busy"] = False
            inline_button.configure(state="normal" if active["frame_result"] is not None else "disabled")
            context_button.configure(state="normal")
            exe = shutil.which("ffplay")
            if exe:
                previous = active["player"]
                if previous is not None and previous.poll() is None:
                    previous.terminate()
                active["player"] = subprocess.Popen(
                    [exe, "-hide_banner", "-loglevel", "error", "-autoexit",
                     "-window_title", "YMD · review context", str(path)],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            elif not webbrowser.open(path.as_uri()):
                detail.configure(text=f"Open the local preview file: {path}")

        def play():
            if active["time"] is None or active["inline_busy"] or active["audio_busy"]:
                return
            actual = active["time"][1]
            stop_inline()
            active["audio_busy"] = True
            inline_button.configure(state="disabled")
            context_button.configure(state="disabled")
            try:
                folder = Path(tempfile.mkdtemp(prefix="context-", dir=report_path.parent))
            except OSError as exc:
                detail.configure(text=f"Could not create a local context preview: {exc}")
                active["audio_busy"] = False
                inline_button.configure(state="normal" if active["frame_result"] is not None else "disabled")
                context_button.configure(state="normal")
                return
            run_decoder(lambda: context_clip(source_path, folder / "review.mp4", actual, duration,
                                             indexed_video, audio.get("stream_index")), play_clip)

        inline_button = ttk.Button(actions, text="Preview ±3s", command=inline, state="disabled")
        context_button = ttk.Button(actions, text="With audio", command=play)
        context_button.configure(state="disabled")
        copy_button = ttk.Button(actions, text="Copy time", command=copy, state="disabled")
        decision_box = ttk.Combobox(actions, values=list(decision_ids), width=10, state="disabled")
        controls = (inline_button, context_button, copy_button, decision_box)
        control_columns = None

        def fit_review_controls(event):
            nonlocal control_columns
            columns = 4 if event.width >= sum(w.winfo_reqwidth() + 8 for w in controls) else 2
            if columns == control_columns:
                return
            control_columns = columns
            for index, widget in enumerate(controls):
                widget.grid(row=index // columns, column=index % columns, sticky="w", padx=(0, 8), pady=2)

        actions.bind("<Configure>", fit_review_controls)
        for index, widget in enumerate(controls):
            widget.grid(row=index // 2, column=index % 2, sticky="w", padx=(0, 8), pady=2)

        strip_markers = []

        def draw_findings_timeline(_event=None):
            strip_markers.clear()
            width = strip.winfo_width()
            strip.delete("all")
            if width < 60:
                return
            visible = results.get_children()
            markers = finding_markers(((item, rows[item].start) for item in visible if item in rows),
                                       duration, width)
            if not markers:
                strip.create_text(12, 20, anchor="w", text="No timed findings in the shown rows",
                                  fill=SUB, font=(self.font, 9))
                strip.configure(cursor="")
                return
            strip.configure(cursor="hand2")
            strip.create_line(12, 16, width - 12, 16, fill=SUB)
            selected = results.selection()

            for x, items in markers:
                size = 5 if len(items) > 1 else 3
                color = INK if selected and selected[0] in items else ACCENT
                strip.create_rectangle(x - size, 6, x + size, 25, fill=color, outline="")
                strip_markers.append((x, items))
            strip.create_text(12, 36, anchor="w", text="00:00", fill=SUB, font=(self.font, 8))
            strip.create_text(width - 12, 36, anchor="e", text=format_time(duration),
                              fill=SUB, font=(self.font, 8))
            if width > 370:
                strip.create_text(width / 2, 36, text="Click marks · click again to cycle",
                                  fill=SUB, font=(self.font, 8))

        def jump_from_timeline(event):
            if not 4 <= event.y <= 28:
                return
            marker = min(strip_markers, key=lambda entry: abs(entry[0] - event.x), default=None)
            if marker is None or abs(marker[0] - event.x) > 5:
                return
            items = marker[1]
            current = results.selection()
            index = (items.index(current[0]) + 1) % len(items) if current and current[0] in items else 0
            item = items[index]
            results.selection_set(item)
            results.focus(item)
            results.see(item)
            results.focus_set()

        strip.bind("<Configure>", draw_findings_timeline)
        strip.bind("<Button-1>", jump_from_timeline)

        def filter_findings():
            visible = 0
            pending = 0
            previous = results.selection()
            for item in rows:
                resolved = results.set(item, "decision") in ("Intentional", "Fixed")
                if not resolved:
                    pending += 1
                if show_all.get() or not resolved:
                    results.reattach(item, "", "end")
                    visible += 1
                else:
                    results.detach(item)
            filter_label.configure(text=f"{pending} open · {len(rows) - pending} resolved")
            if visible:
                results.detach(empty_row)
            else:
                results.reattach(empty_row, "", "end")
            if previous and previous[0] not in results.get_children():
                results.selection_remove(previous)
                select()
            draw_findings_timeline()

        def save_decision(_event=None):
            selected = results.selection()
            if not decisions or not selected or selected[0] not in rows:
                return
            choice = decision_box.get()
            try:
                decisions.set(rows[selected[0]], decision_ids[choice])
            except (OSError, ValueError) as exc:
                messagebox.showerror("Decision not saved", str(exc), parent=preview)
                return
            results.set(selected[0], "decision", choice)
            filter_findings()

        toggle.configure(command=filter_findings)
        filter_findings()
        decision_box.bind("<<ComboboxSelected>>", save_decision)
        def select_and_draw(event):
            select(event)
            draw_findings_timeline()

        def keyboard_preview(_event):
            inline_button.invoke()
            return "break"

        def keyboard_still(_event):
            if active["inline"] is not None:
                return_to_frame()
            return "break"

        results.bind("<<TreeviewSelect>>", select_and_draw)
        results.bind("<Return>", keyboard_preview)
        results.bind("<Escape>", keyboard_still)
        preview.after_idle(results.focus_set)
        def save_report():
            target = filedialog.asksaveasfilename(parent=preview, title="Save a new HTML report copy",
                                                initialfile=source_path.stem + "-preflight.html",
                                                defaultextension=".html", filetypes=[("HTML report", "*.html")],
                                                confirmoverwrite=False)
            if not target:
                return
            try:
                save_html_copy(report_path, Path(target))
            except FileExistsError:
                messagebox.showerror("Choose a new filename", "That file already exists. Nothing was overwritten.",
                                     parent=preview)
            except (OSError, ValueError) as exc:
                messagebox.showerror("Could not save the report", str(exc), parent=preview)
            else:
                save_button.configure(text="Saved HTML")
                preview.after(1800, lambda: save_button.configure(text="Save HTML…"))

        ttk.Button(footer, text="Open full HTML report", command=lambda: webbrowser.open(report_path.as_uri())).pack(side="left", ipady=7)
        save_button = ttk.Button(footer, text="Save HTML…", command=save_report)
        save_button.pack(side="left", padx=(8, 0), ipady=7)

        def set_timeline():
            dialog = tk.Toplevel(preview, bg=BG)
            dialog.title("Timeline start and frame rate")
            dialog.transient(preview)
            body = tk.Frame(dialog, bg=BG, padx=18, pady=17)
            body.pack(fill="both", expand=True)
            self.label(body, "Non-drop timecode only (HH:MM:SS:FF)", 13, bold=True).pack(anchor="w")
            self.label(body, "First frame of the export on your editing timeline", 11, color=SUB).pack(anchor="w", pady=(9, 0))
            start = ttk.Entry(body, width=24)
            start.insert(0, timeline["start"] or "00:00:00:00")
            start.pack(anchor="w")
            self.label(body, "Timeline fps (e.g. 25, 30000/1001)", 11, color=SUB).pack(anchor="w", pady=(9, 0))
            fps = ttk.Entry(body, width=24)
            fps.insert(0, timeline["fps"] or "25")
            fps.pack(anchor="w")

            def apply():
                offset, rate = start.get().strip(), fps.get().strip()
                try:
                    timeline_timecode(0, offset, rate)
                except ValueError as exc:
                    messagebox.showerror("Invalid timeline setting", str(exc), parent=dialog)
                    return
                timeline.update(start=offset, fps=rate)
                dialog.destroy()
                select()

            def clear():
                timeline.update(start=None, fps=None)
                dialog.destroy()
                select()

            buttons = tk.Frame(body, bg=BG)
            buttons.pack(anchor="w", pady=(12, 0))
            self.button(buttons, "Use timeline time", apply, primary=True).pack(side="left")
            self.button(buttons, "Use export time", clear).pack(side="left", padx=7)
            dialog.grab_set()

        ttk.Button(footer, text="Timeline timecode", command=set_timeline).pack(side="left", padx=8, ipady=7)

        def close_review():
            active["closed"] = True
            stop_inline()
            if active["player"] is not None and active["player"].poll() is None:
                active["player"].terminate()
            pool.shutdown(wait=False, cancel_futures=True)
            if close_review in self.review_windows:
                self.review_windows.remove(close_review)
            preview.destroy()

        ttk.Button(footer, text="Back", command=close_review).pack(side="left", padx=9, ipady=7)
        self.label(footer, "↑/↓ Select  ·  Enter Preview  ·  Esc Still", 10, color=SUB).pack(side="right")
        preview.protocol("WM_DELETE_WINDOW", close_review)
        self.review_windows.append(close_review)

    def close(self):
        if self.process is not None or self.batch_busy:
            messagebox.showinfo("Scan in progress", "Wait for the scan to finish before closing.")
            return
        for close_review in self.review_windows[:]:
            close_review()
        self.root.destroy()


def main():
    root = tk.Tk()
    Desktop(root)
    root.mainloop()


if __name__ == "__main__":
    main()
