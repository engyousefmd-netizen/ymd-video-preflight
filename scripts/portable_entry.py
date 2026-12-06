"""Bootstrap the Windows portable app without an installed Python."""
from __future__ import annotations

import argparse
from contextlib import redirect_stderr, redirect_stdout
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import time
import webbrowser

from ymd_preflight import __version__
from ymd_preflight.cli import main as cli_main
if __package__:
    from .desktop import Desktop, main as desktop_main
else:
    from desktop import Desktop, main as desktop_main


FFMPEG_DOWNLOAD_PAGE = "https://ffmpeg.org/download.html"
ENGINE_TOOLS = ("ffmpeg", "ffprobe")


def _missing_engines() -> list[str]:
    return [tool for tool in ENGINE_TOOLS if not shutil.which(tool)]


def _prepend_paths(paths: list[str]) -> None:
    if not paths:
        return
    current = os.environ.get("PATH", "").split(os.pathsep)
    os.environ["PATH"] = os.pathsep.join(dict.fromkeys([*paths, *filter(None, current)]))


def _configure_ffmpeg_path() -> list[str]:
    if getattr(sys, "frozen", False):
        folder = Path(sys.executable).resolve().parent
        candidates = (folder / "ffmpeg" / "bin", folder / "ffmpeg", folder)
        paths = [str(directory) for directory in candidates if directory.is_dir()]
        _prepend_paths(paths)
    return _missing_engines()


def _choose_engine_path(folder: Path) -> bool:
    """Use a pair selected by the editor, only in this process."""
    try:
        folder = folder.expanduser().resolve()
    except (OSError, RuntimeError):
        return False
    if os.pathsep in str(folder):
        return False
    suffix = ".exe" if os.name == "nt" else ""
    for directory in (folder, folder / "bin"):
        executables = [directory / (tool + suffix) for tool in ENGINE_TOOLS]
        if all(path.is_file() and os.access(path, os.X_OK) for path in executables):
            _prepend_paths([str(directory)])
            return True
    return False


def _first_run_setup(missing: list[str]) -> bool:
    """Explain missing engines and let the editor recover without restarting."""
    import tkinter as tk
    from tkinter import filedialog, ttk

    root = tk.Tk()
    root.title("YMD Video Preflight · First-run setup")
    root.minsize(550, 310)
    shell = ttk.Frame(root, padding=20)
    shell.pack(fill="both", expand=True)
    ttk.Label(shell, text="Connect FFmpeg to scan videos", font=("TkDefaultFont", 14, "bold")).pack(anchor="w")
    message = tk.StringVar(root, "Missing: " + ", ".join(missing))
    ttk.Label(shell, textvariable=message, wraplength=500).pack(anchor="w", pady=(12, 3))
    ttk.Label(shell, text=("If you already have FFmpeg, select its extracted folder or bin folder. "
                           "Both FFmpeg and FFprobe must be there. The selection lasts for this session "
                           "and does not change your system PATH."),
              wraplength=500).pack(anchor="w", pady=(4, 6))
    ttk.Label(shell, text=("For future launches, put a trusted build in an ffmpeg folder beside the EXE, "
                           "or use a build already on PATH. This app does not download or install anything."),
              wraplength=500).pack(anchor="w", pady=(0, 11))
    actions = ttk.Frame(shell)
    actions.pack(fill="x")
    ready = False

    def recheck():
        nonlocal ready
        current = _configure_ffmpeg_path()
        if current:
            message.set("Still missing: " + ", ".join(current))
            return
        ready = True
        root.destroy()

    def select_folder():
        selected = filedialog.askdirectory(parent=root, title="Choose an official FFmpeg or bin folder",
                                           mustexist=True)
        if not selected:
            return
        if not _choose_engine_path(Path(selected)):
            message.set("That folder needs both FFmpeg and FFprobe. Try the extracted build’s bin folder.")
            return
        recheck()

    def download_page():
        if not webbrowser.open(FFMPEG_DOWNLOAD_PAGE):
            message.set("Open the FFmpeg project page: " + FFMPEG_DOWNLOAD_PAGE)

    ttk.Button(actions, text="Choose FFmpeg folder…", command=select_folder).pack(side="left")
    ttk.Button(actions, text="Check again", command=recheck).pack(side="left", padx=7)
    ttk.Button(actions, text="FFmpeg downloads", command=download_page).pack(side="left")
    ttk.Button(shell, text="Close", command=root.destroy).pack(anchor="w", pady=(12, 0))
    root.mainloop()
    return ready


def _compact_review_smoke(root, app) -> bool:
    from tkinter import filedialog, ttk

    def walk(widget):
        for child in widget.winfo_children():
            yield child
            yield from walk(child)

    app.review()
    root.update()
    review = next((w for w in root.winfo_children()
                   if getattr(w, "title", lambda: "")() == "YMD Video Preflight results"), None)
    if review is None:
        return False
    try:
        review.geometry("830x590+0+0")
        root.update()
        table = next((w for w in walk(review) if isinstance(w, ttk.Treeview)), None)
        if table is None:
            return False
        cue = next((key for key in table.get_children() if "cue 2" in table.set(key, "location")), None)
        if cue is None:
            return False
        table.selection_set(cue)
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            root.update()
            decoded = any("Decoded frame:" in str(w.cget("text")) for w in walk(review)
                          if w.winfo_class() == "Label")
            footer = next((w for w in walk(review)
                           if isinstance(w, ttk.Button) and w.cget("text") == "Open full HTML report"), None)
            if decoded and footer is not None:
                save = next((w for w in walk(review)
                             if isinstance(w, ttk.Button) and w.cget("text") == "Save HTML…"), None)
                if not (footer.winfo_height() >= 21 and footer.winfo_ismapped() and
                        save is not None and save.winfo_height() >= 21 and save.winfo_ismapped()):
                    return False
                with TemporaryDirectory(prefix="ymd-portable-report-") as folder:
                    target = Path(folder) / "saved.html"
                    select = filedialog.asksaveasfilename
                    filedialog.asksaveasfilename = lambda **_: str(target)
                    try:
                        save.invoke()
                    finally:
                        filedialog.asksaveasfilename = select
                    return target.is_file() and target.read_bytes() == app.report.read_bytes()
            time.sleep(.03)
        return False
    finally:
        for close in list(app.review_windows):
            close()


def _smoke(args: list[str]) -> int:
    """Build the real main window and record evidence for CI without a watcher."""
    import tkinter as tk

    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--sample-ui", action="store_true")
    options = parser.parse_args(args)
    root = tk.Tk()
    try:
        root.withdraw()
        app = Desktop(root)
        root.update_idletasks()
        sample_result = None
        review_result = None
        if options.sample_ui:
            app.try_sample()
            deadline = time.monotonic() + 45
            while app.process is not None and time.monotonic() < deadline:
                root.update()
                time.sleep(.03)
            result = app.report_data or {}
            sample_result = bool(result.get("analysis", {}).get("full_scan") is True
                                 and (result.get("events") or {}).get("black")
                                 and (result.get("subtitles") or {}).get("issues"))
            if app.process is not None:
                app.process.kill()
                app.process.wait(timeout=4)
            if sample_result:
                review_result = _compact_review_smoke(root, app)
        evidence = {
            "version": __version__,
            "frozen": bool(getattr(sys, "frozen", False)),
            "tk": root.tk.call("package", "provide", "Tk"),
            "window_title": root.title(),
            "ffmpeg": bool(shutil.which("ffmpeg")),
            "ffprobe": bool(shutil.which("ffprobe")),
            "sample_ui_scan": sample_result,
            "sample_ui_compact_review": review_result,
        }
        options.output.write_text(json.dumps(evidence), encoding="utf-8")
        if options.sample_ui and not (sample_result and review_result):
            return 2
    finally:
        root.destroy()
    return 0


def main() -> int:
    args = sys.argv[1:]
    missing = _configure_ffmpeg_path()
    if args[:1] == ["--portable-smoke"]:
        return _smoke(args[1:])
    if args[:1] == ["--cli"]:
        return cli_main(args[1:])
    if missing and not _first_run_setup(missing):
        return 2
    desktop_main()
    return 0


if __name__ == "__main__":
    # The windowed Windows bootloader does not supply Python streams. Keep CLI
    # argparse/errors usable and allow the GUI or CI to capture diagnostics.
    log = os.environ.get("YMD_PORTABLE_LOG")
    if log or sys.stdout is None or sys.stderr is None:
        with open(log or os.devnull, "w", encoding="utf-8", errors="replace") as stream:
            with redirect_stdout(stream), redirect_stderr(stream):
                raise SystemExit(main())
    raise SystemExit(main())
