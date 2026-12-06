"""Run the included synthetic sample without installing a Python package."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--language", choices=("ar", "en"), default="en")
    parser.add_argument("--output", type=Path, help="New or empty report directory.")
    args = parser.parse_args(argv)
    project = Path(__file__).resolve().parents[1]
    sample = project / "examples" / "media"
    if not all((sample / name).is_file() for name in ("synthetic-review.mp4", "captions.srt")):
        parser.error("Bundled demo files were not found; use a complete repository ZIP.")
    try:
        if args.output is None:
            # Persistent, separate run folders let users repeat the demo safely.
            home = Path.cwd() / "reports"
            home.mkdir(exist_ok=True)
            output = Path(tempfile.mkdtemp(prefix="demo-", dir=home))
        else:
            output = args.output.expanduser().resolve()
        result = subprocess.run(
            [sys.executable, "-m", "ymd_preflight", str(sample / "synthetic-review.mp4"),
             "--srt", str(sample / "captions.srt"), "--profile", "vertical-social",
             "--fail-on", "never", "--language", args.language, "--output", str(output)],
            cwd=project,
            check=False,
        )
        if result.returncode == 0:
            print("Open in a browser: " + os.fspath(output / "report.html"))
        return result.returncode
    except OSError as exc:
        print(f"YMD demo: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
