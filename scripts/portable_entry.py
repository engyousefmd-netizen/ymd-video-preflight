"""Bootstrap the Windows portable app without an installed Python."""
from __future__ import annotations

import argparse
from contextlib import redirect_stderr, redirect_stdout
import json
import os
from pathlib import Path
import shutil
import sys
import time

from ymd_preflight import __version__
from ymd_preflight.cli import main as cli_main
from desktop import Desktop, main as desktop_main


def _configure_ffmpeg_path() -> list[str]:
    if getattr(sys, "frozen", False):
        folder = Path(sys.executable).resolve().parent
        candidates = (folder / "ffmpeg" / "bin", folder / "ffmpeg", folder)
        paths = [str(directory) for directory in candidates if directory.is_dir()]
        os.environ["PATH"] = os.pathsep.join([*paths, os.environ.get("PATH", "")])
    return [tool for tool in ("ffmpeg", "ffprobe") if not shutil.which(tool)]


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
        evidence = {
            "version": __version__,
            "frozen": bool(getattr(sys, "frozen", False)),
            "tk": root.tk.call("package", "provide", "Tk"),
            "window_title": root.title(),
            "ffmpeg": bool(shutil.which("ffmpeg")),
            "ffprobe": bool(shutil.which("ffprobe")),
            "sample_ui_scan": sample_result,
        }
        options.output.write_text(json.dumps(evidence), encoding="utf-8")
        if options.sample_ui and not sample_result:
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
    if missing:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            "YMD Video Preflight: FFmpeg required",
            "Missing: " + ", ".join(missing) + "\n\n"
            "Download a Windows FFmpeg build from ffmpeg.org/download.html.\n"
            "Extract its bin directory into an ffmpeg folder next to "
            "YMDVideoPreflight.exe (ffmpeg\\bin\\ffmpeg.exe), then reopen the app.\n"
            "An FFmpeg installation already on PATH works too.",
            parent=root,
        )
        root.destroy()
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
