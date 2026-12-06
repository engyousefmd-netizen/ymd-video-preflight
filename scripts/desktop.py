"""A small graphical launcher for the local YMD Preflight scanner."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import base64
import json
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import webbrowser

if __package__ in (None, ""):  # Also runnable directly from a source checkout.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ymd_preflight.review import clamp_time, context_clip, findings, preview_frame, source_signature


ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples" / "media"
BG, PANEL, INK, SUB, ACCENT = "#14201f", "#223331", "#f2f7f4", "#c6d2ce", "#d6edab"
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


def scan_command(video: Path, captions: Path | None, profile: str,
                 language: str, output: Path) -> list[str]:
    command = [sys.executable, "-m", "ymd_preflight", str(video), "--output", str(output),
               "--profile", profile, "--language", language, "--fail-on", "never"]
    if captions is not None:
        command.extend(["--srt", str(captions)])
    return command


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
        self.process: subprocess.Popen | None = None
        self.output_log = None
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.font = "DejaVu Sans"
        self.container = tk.Frame(window, bg=BG)
        self.container.pack(fill="both", expand=True, padx=50, pady=35)
        self.inputs = []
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
        self.label(c, "YMD  /  LOCAL VIDEO QC", 12, color=ACCENT, bold=True).pack(anchor="w")
        self.label(c, "Video Preflight", 34, bold=True).pack(anchor="w", pady=(5, 4))
        self.label(c, "Choose an export and review the timestamps before delivery.", color=SUB).pack(anchor="w")
        form = tk.Frame(c, bg=BG)
        form.pack(fill="x", pady=(29, 17))
        form.grid_columnconfigure(1, weight=1)
        self.video_name = self.make_file_row(form, "1  Video", 0, "Choose video", lambda: self.pick(False))
        self.srt_name = self.make_file_row(form, "2  SRT captions", 1, "Choose SRT", lambda: self.pick(True))
        options = tk.Frame(c, bg=BG)
        options.pack(fill="x", pady=(7, 22))
        self.label(options, "3  Delivery profile", 15, bold=True).pack(side="left", padx=(0, 16))
        self.profile = ttk.Combobox(options, values=list(PROFILES), state="readonly",
                                    font=(self.font, 15), width=19)
        self.profile.set("General")
        self.profile.pack(side="left", padx=(0, 26), ipady=5)
        self.label(options, "Report language", 15, bold=True).pack(side="left", padx=(0, 12))
        self.language = ttk.Combobox(options, values=("English", "Arabic"), state="readonly",
                                     font=(self.font, 15), width=12)
        self.language.set("English")
        self.language.pack(side="left", ipady=5)
        actions = tk.Frame(c, bg=BG)
        actions.pack(fill="x", pady=(3, 15))
        self.run_button = self.button(actions, "Run checks", self.run, primary=True)
        self.run_button.pack(side="left")
        self.review_button = self.button(actions, "View results", self.review)
        self.review_button.pack(side="left", padx=12)
        self.review_button.configure(state="disabled")
        self.status = self.label(c, "No files uploaded. The source stays unchanged.", 14, color=SUB)
        self.status.pack(anchor="w", pady=(6, 0))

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
            self.srt_name.configure(text=self.captions.name, fg=INK)
        else:
            self.video = Path(file)
            self.captions = None
            self.video_name.configure(text=self.video.name, fg=INK)
            self.srt_name.configure(text="Optional", fg=SUB)
        self.review_button.configure(state="disabled")
        self.status.configure(text="Ready to run local checks.")

    def run(self):
        if self.process is not None:
            return
        if not self.video:
            self.status.configure(text="Choose a video before running the checks.", fg="#ffc578")
            return
        try:
            self.scan_source = self.video
            self.scan_signature = source_signature(self.video)
            target = Path(tempfile.mkdtemp(prefix="ymd-preflight-"))
            self.report = target / "report.html"
            lang = "ar" if self.language.get() == "Arabic" else "en"
            self.output_log = tempfile.TemporaryFile()
            self.process = subprocess.Popen(
                scan_command(self.video, self.captions, PROFILES[self.profile.get()], lang, target),
                cwd=ROOT, stdin=subprocess.DEVNULL, stdout=self.output_log, stderr=subprocess.STDOUT,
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
            self.status.configure(text=f"{status}  |  {counts['warn']} review notes  ·  {counts['fail']} failed",
                                  fg="#ffc578" if code or counts["warn"] or counts["fail"] else ACCENT)
        else:
            self.status.configure(text="Scan did not produce a report.", fg="#ffc578")
            messagebox.showerror("Preflight did not finish", output or f"Process returned {code}.")

    def review(self):
        if not self.report_data or not self.report or not self.scan_source:
            return
        report = self.report_data
        report_path = self.report
        source_path, signature = self.scan_source, self.scan_signature
        video = report.get("video") or {}
        audio = report.get("audio") or {}
        # The selected picture may be shorter than the overall container.
        duration = report["source"]["duration_seconds"]
        if video.get("duration_seconds") is not None:
            duration = video["duration_seconds"] + video.get("timeline_start_seconds", 0)
        indexed_video = video.get("stream_index")

        preview = tk.Toplevel(self.root, bg=BG)
        preview.geometry(self.root.winfo_geometry())
        preview.title("YMD Video Preflight results")
        box = tk.Frame(preview, bg=BG)
        box.pack(expand=True, fill="both", padx=39, pady=25)
        self.label(box, "RESULTS  /  LOCAL REVIEW", 11, color=ACCENT, bold=True).pack(anchor="w")
        self.label(box, report["source"]["name"], 25, bold=True).pack(anchor="w", pady=(2, 3))
        counts = report["summary"]["counts"]
        scan_state = "Full scan" if report["analysis"]["full_scan"] else "Incomplete scan"
        self.label(box, f"{scan_state}   ·   {counts['warn']} checks to review   ·   {counts['fail']} failed",
                   14, color=SUB).pack(anchor="w", pady=(0, 12))

        main = tk.Frame(box, bg=BG)
        main.pack(fill="both", expand=True)
        main.grid_columnconfigure(0, weight=1, minsize=285)
        main.grid_columnconfigure(1, weight=1, minsize=315)
        main.grid_rowconfigure(0, weight=1)
        table = tk.Frame(main, bg=BG)
        table.grid(row=0, column=0, sticky="nsew", padx=(0, 13))
        panel = tk.Frame(main, bg=PANEL)
        panel.grid(row=0, column=1, sticky="nsew")
        results = ttk.Treeview(table, show="headings", columns=("kind", "location"), selectmode="browse")
        style = ttk.Style(preview)
        style.configure("Treeview", font=(self.font, 11), rowheight=29)
        style.configure("Treeview.Heading", font=(self.font, 11, "bold"))
        results.heading("kind", text="Finding", anchor="w")
        results.heading("location", text="Click to jump", anchor="w")
        results.column("kind", width=170, minwidth=115, anchor="w")
        results.column("location", width=154, minwidth=100, anchor="w")
        rows = {}
        for row in findings(report):
            location = format_time(row.start) if row.start is not None else "—"
            if row.cue is not None:
                location = f"{location} · cue {row.cue}" if row.start is not None else f"Cue {row.cue}"
            rows[results.insert("", "end", values=(row.kind, location))] = row
        if not rows:
            results.insert("", "end", values=("No flagged items", "—"))
        scroll = ttk.Scrollbar(table, orient="vertical", command=results.yview)
        scroll.pack(side="right", fill="y")
        results.configure(yscrollcommand=scroll.set)
        results.pack(side="left", fill="both", expand=True)

        frame_label = tk.Label(panel, bg=PANEL, fg=INK, text="Choose a timed finding to see the frame.",
                               font=(self.font, 12))
        frame_label.pack(fill="both", expand=True, pady=(8, 0))
        detail = tk.Label(panel, bg=PANEL, fg=INK, text="", justify="left", anchor="w",
                          font=(self.font, 11), wraplength=440, padx=12, pady=8)
        detail.pack(fill="x")
        detail.bind("<Configure>", lambda event: detail.configure(wraplength=max(150, event.width - 25)))
        actions = tk.Frame(panel, bg=PANEL)
        actions.pack(fill="x", padx=10, pady=(2, 9))
        active = {"time": None, "generation": 0, "pending": None, "player": None, "closed": False}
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

            future = pool.submit(verified)
            if frame:
                active["pending"] = future

            def poll():
                if active["closed"] or (frame and generation != active["generation"]):
                    return
                if not future.done():
                    preview.after(80, poll)
                    return
                try:
                    handler(future.result())
                except Exception as exc:
                    detail.configure(text=str(exc))
                    if frame:
                        frame_label.configure(image="", text="Frame unavailable")
                    else:
                        context_button.configure(state="normal")
            preview.after(80, poll)

        def show_image(data):
            picture = tk.PhotoImage(data=base64.b64encode(data).decode("ascii"), master=preview)
            max_width = max(260, panel.winfo_width() - 16)
            if picture.width() > max_width:
                picture = picture.subsample((picture.width() + max_width - 1) // max_width)
            frame_label.image = picture
            frame_label.configure(text="", image=picture)

        def select(_event=None):
            selected = results.selection()
            row = rows.get(selected[0]) if selected else None
            active["time"] = None
            copy_button.configure(state="disabled")
            context_button.configure(state="disabled")
            if not row:
                return
            text = f"{row.kind}: {row.detail}"
            if row.start is None or indexed_video is None:
                active["generation"] += 1
                detail.configure(text=text)
                frame_label.configure(image="", text="There is no timed picture for this finding.")
                return
            actual = clamp_time(row.start, duration)
            active["time"] = (row.start, actual)
            context_button.configure(state="normal")
            copy_button.configure(state="normal")
            label = format_time(row.start)
            if abs(actual - row.start) > .001:
                label += f" (showing last available area: {format_time(actual)})"
            detail.configure(text=f"{label}  ·  {text}")
            frame_label.configure(image="", text="Loading frame…")
            run_decoder(lambda: preview_frame(source_path, actual, duration, indexed_video), show_image, frame=True)

        def copy():
            if active["time"] is not None:
                preview.clipboard_clear()
                preview.clipboard_append(format_time(active["time"][0]))
                copy_button.configure(text="Copied")
                preview.after(900, lambda: copy_button.configure(text="Copy time"))

        def play_clip(path):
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
            if active["time"] is None:
                return
            actual = active["time"][1]
            context_button.configure(state="disabled")
            try:
                folder = Path(tempfile.mkdtemp(prefix="context-", dir=report_path.parent))
            except OSError as exc:
                detail.configure(text=f"Could not create a local context preview: {exc}")
                context_button.configure(state="normal")
                return
            run_decoder(lambda: context_clip(source_path, folder / "review.mp4", actual, duration,
                                             indexed_video, audio.get("stream_index")), play_clip)

        context_button = self.button(actions, "Play context ±3s", play, primary=True)
        context_button.pack(side="left")
        context_button.configure(state="disabled")
        copy_button = self.button(actions, "Copy time", copy)
        copy_button.pack(side="left", padx=7)
        copy_button.configure(state="disabled")
        results.bind("<<TreeviewSelect>>", select)
        footer = tk.Frame(box, bg=BG)
        footer.pack(fill="x", pady=(10, 0))
        self.button(footer, "Open full HTML report", lambda: webbrowser.open(report_path.as_uri())).pack(side="left")

        def close_review():
            active["closed"] = True
            if active["player"] is not None and active["player"].poll() is None:
                active["player"].terminate()
            pool.shutdown(wait=False, cancel_futures=True)
            preview.destroy()

        self.button(footer, "Back", close_review).pack(side="left", padx=9)
        preview.protocol("WM_DELETE_WINDOW", close_review)

    def close(self):
        if self.process is not None:
            messagebox.showinfo("Scan in progress", "Wait for the scan to finish before closing.")
            return
        self.root.destroy()


def main():
    root = tk.Tk()
    Desktop(root)
    root.mainloop()


if __name__ == "__main__":
    main()
