# First run · Windows x64 portable

1. Download `YMD-Video-Preflight-v0.2.3-Windows-x64-Portable.zip` from the [v0.2.3 prerelease](https://github.com/engyousefmd-netizen/ymd-video-preflight/releases/tag/v0.2.3). Extract the entire ZIP, keeping the `_internal` folder next to the EXE. This unsigned prerelease packages Python and Tk; no separate Python installation is required.
2. If FFmpeg and ffprobe already work on your Windows PATH, skip this step. Otherwise follow a Windows build link on [FFmpeg's official download page](https://ffmpeg.org/download.html#build-windows), extract it, and copy its `bin` folder to `ffmpeg\bin` next to `YMDVideoPreflight.exe`. The portable app looks there without changing system PATH or downloading/installing anything automatically. Use a trusted build that includes FFmpeg's detection filters; playback previews additionally need `libx264` and AAC support. `ffplay.exe` is optional.
3. Open `YMDVideoPreflight.exe`. Start with the supplied synthetic sample in the file chooser. Pick a video, optionally pick its SRT file, and run the scan. The browser report is generated locally; the tool does not upload or modify the video.

```text
YMDVideoPreflight/
  YMDVideoPreflight.exe
  _internal/
  START-HERE.md
  ffmpeg/           (optional if installed on PATH)
    bin/
      ffmpeg.exe
      ffprobe.exe
      ffplay.exe    (optional)
```

على ويندوز: فكّ الـZIP بالكامل، واضغط `YMDVideoPreflight.exe`. مفيش داعي تنزّل Python. لو FFmpeg مش متسطّب، حمّله من الرابط الرسمي فوق، وحط فولدر `bin` جوا فولدر `ffmpeg` جنب ملف التشغيل. الأداة ما بترفعش ملفاتك.

## What is and isn't distributed

The app is MIT-licensed. The package includes separately licensed Python and Tcl/Tk components and their notices. PyInstaller's bootloader distribution uses its [bundling exception](https://pyinstaller.org/en/stable/license.html). FFmpeg and its binaries are not shipped in this ZIP; use a separately supplied build under that distributor's terms. See [FFmpeg's licensing information](https://ffmpeg.org/legal.html).

GitHub Actions builds the ZIP, instantiates the packaged Tk window, scans a known sample and opens its frame review at the supported compact size and saves an HTML copy in the packaged executable, and verifies the input hash stays unchanged. The `.sha256` asset lets you verify the download: `Get-FileHash .\YMD-Video-Preflight-v0.2.3-Windows-x64-Portable.zip -Algorithm SHA256`. A hash is not a code signature. The release does not claim independent editor adoption or certified media delivery.

If FFmpeg or FFprobe is missing, the EXE opens first-run setup instead of
exiting. Choose the folder containing **both** tools, or put an official build
in `ffmpeg/bin` next to the EXE and use **Check again**. Selecting a folder
changes only this running process. Nothing is downloaded or installed; use the
[FFmpeg project download page](https://ffmpeg.org/download.html) for trusted
build links.
