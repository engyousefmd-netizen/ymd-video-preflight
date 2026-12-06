"""Stage notices for the Python and Tcl/Tk runtimes in a portable build."""
from __future__ import annotations

from argparse import ArgumentParser
from pathlib import Path
import re
import sys
from tkinter import Tk
from urllib.request import urlopen


def notice(url: str) -> bytes:
    # Fetch only named official upstream license texts, never executables.
    with urlopen(url, timeout=30) as response:
        data = response.read(400_001)
    if not 100 < len(data) <= 400_000 or b"<html" in data[:300].lower():
        raise ValueError(f"Invalid license text at {url}")
    return data


def main() -> int:
    parser = ArgumentParser()
    parser.add_argument("bundle", type=Path)
    args = parser.parse_args()
    args.bundle.mkdir(parents=True, exist_ok=True)
    python_version = ".".join(map(str, sys.version_info[:3]))
    python_license = Path(sys.base_prefix) / "LICENSE.txt"
    if python_license.is_file():
        text = python_license.read_bytes()
    else:
        text = notice(f"https://raw.githubusercontent.com/python/cpython/v{python_version}/LICENSE")
    (args.bundle / "LICENSE-Python.txt").write_bytes(text)

    root = Tk()
    root.withdraw()
    try:
        versions = {name: str(root.tk.call("package", "provide", name)) for name in ("Tcl", "Tk")}
    finally:
        root.destroy()
    names = {"Tcl": "tcl", "Tk": "tk"}
    for name, version in versions.items():
        if re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version) is None:
            raise ValueError(f"Cannot locate upstream license for {name} {version!r}")
        tag = "core-" + version.replace(".", "-")
        url = f"https://raw.githubusercontent.com/tcltk/{names[name]}/{tag}/license.terms"
        (args.bundle / f"LICENSE-{name}.txt").write_bytes(notice(url))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
