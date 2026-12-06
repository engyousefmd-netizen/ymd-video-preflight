"""A small graphical launcher for the local YMD Preflight scanner."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import webbrowser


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
        if not self.report_data:
            return
        report = self.report_data
        report_path = self.report
        preview = tk.Toplevel(self.root, bg=BG)
        preview.geometry(self.root.winfo_geometry())
        preview.title("YMD Video Preflight results")
        box = tk.Frame(preview, bg=BG)
        box.pack(expand=True, fill="both", padx=55, pady=29)
        source = report["source"]
        self.label(box, "RESULTS  /  ACTUAL SCAN", 12, color=ACCENT, bold=True).pack(anchor="w")
        self.label(box, source["name"], 27, bold=True).pack(anchor="w", pady=(5, 3))
        counts = report["summary"]["counts"]
        scan_state = "Full scan" if report["analysis"]["full_scan"] else "Incomplete scan"
        self.label(box, f"{scan_state}   ·   {counts['pass']} passed   ·   {counts['warn']} review   ·   {counts['fail']} failed",
                   16, color=SUB).pack(anchor="w", pady=(0, 19))
        table = tk.Frame(box, bg=BG)
        table.pack(fill="both", expand=True)
        results = ttk.Treeview(table, show="headings", columns=("kind", "location", "detail"), height=8)
        style = ttk.Style(preview)
        style.configure("Treeview", font=(self.font, 13), rowheight=33)
        style.configure("Treeview.Heading", font=(self.font, 13, "bold"))
        for key, title, width in (("kind", "Finding", 177), ("location", "Where to look", 242), ("detail", "Result", 665)):
            results.heading(key, text=title, anchor="w")
            results.column(key, width=width, anchor="w")
        timeline = [
            (e["start"], kind, e) for kind, spans in report["events"].items() for e in spans
        ]
        for _, kind, event in sorted(timeline, key=lambda row: row[0]):
            results.insert("", "end", values=(kind.title(), f"{format_time(event['start'])} – {format_time(event['end'])}",
                                               "Review the marked interval"))
        for issue in (report["subtitles"] or {}).get("issues", []):
            results.insert("", "end", values=("Captions", f"Cue {issue['cue']}" if issue["cue"] is not None else "SRT file",
                                               issue["message"]))
        groups = {"black_events", "silence_events", "freeze_events", "subtitles"}
        labels = {"fail": "Failed", "warn": "Review"}
        flagged = [x for x in report["checks"] if x["status"] in labels and x["id"] not in groups]
        for check in sorted(flagged, key=lambda x: x["status"] != "fail"):
            results.insert("", "end", values=(check["title"], labels[check["status"]], check["message"]))
        if not results.get_children():
            results.insert("", "end", values=("No flagged items", "—", "Review the export before delivery."))
        scroll = ttk.Scrollbar(table, orient="vertical", command=results.yview)
        scroll.pack(side="right", fill="y")
        results.configure(yscrollcommand=scroll.set)
        results.pack(side="left", fill="both", expand=True)
        self.label(box, "These are review cues. An intentional pause or still may be flagged.", 14, color=SUB).pack(anchor="w", pady=(15, 9))
        self.button(box, "Open full HTML report", lambda: webbrowser.open(report_path.as_uri()), primary=True).pack(side="left", anchor="n")
        self.button(box, "Back", preview.destroy).pack(side="left", anchor="n", padx=12)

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
