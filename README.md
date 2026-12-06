# YMD Video Preflight

[![Tests](https://github.com/engyousefmd-netizen/ymd-video-preflight/actions/workflows/tests.yml/badge.svg)](https://github.com/engyousefmd-netizen/ymd-video-preflight/actions/workflows/tests.yml)

**Local video delivery checks with Arabic and English reports.**

[دليل عربي](README.ar.md) · [How the checks work](docs/CHECKS.md) · [Beta testing guide](docs/FIELD_TESTING.md) · [Contributing](CONTRIBUTING.md)

An early-stage, MIT-licensed command-line tool for small video-editing teams. It turns FFmpeg measurements and SRT checks into a timestamped review report, without uploading footage or changing the source file.

This is an early alpha intended for local testing before delivery. The supplied demonstration uses synthetic media; real-world feedback and maintainer review are welcome.

## What it does

- Reads the selected video/audio streams, display orientation, dimensions, frame rate, and codecs.
- Scans for black segments, silence, and static/frozen segments, with start/end timestamps.
- Measures integrated audio loudness and true peak from FFmpeg's input statistics.
- Checks optional UTF-8 SRT captions for malformed timing, overlaps, captions beyond the video, long lines, and fast reading.
- Writes self-contained **HTML**, **JSON**, and **Markdown** reports, with Arabic/RTL or English layouts.
- Supports editable house profiles and useful exit codes for automation.

Detections are review cues. A still frame, fade or pause can be intentional. The tool does not judge editing quality, transcribe speech, verify caption meaning, measure lip-sync, or certify a file for a social platform.

**Windows x64:** [Download the v0.2.3 portable build](https://github.com/engyousefmd-netizen/ymd-video-preflight/releases/tag/v0.2.3) · [Setup and checksum instructions](docs/PORTABLE.md). No Python installation is needed; FFmpeg is supplied separately.

## Requirements

- Python **3.10+**.
- FFmpeg and ffprobe available on `PATH`, including `blackdetect`, `freezedetect`, `silencedetect`, and `loudnorm` filters.
- A local, self-contained media file. Network protocols are disabled for analysis.

There are no third-party Python runtime dependencies. The demonstration generator also requires the FFmpeg `libx264` encoder; scanning does not require this encoder.

Get FFmpeg from [the official download page](https://ffmpeg.org/download.html). Get Python from [python.org](https://www.python.org/downloads/). Installation and updates of these tools are separate from this project.

## Quick start

**First time?** Try the included sample from the extracted repository: `python3 scripts/try_demo.py` on macOS/Linux, or `py scripts/try_demo.py` on Windows. Add `--language ar` for Arabic. It prints the path to an offline HTML report, writes to a new folder on each run, and never touches the sample files.

### Desktop launcher (no command typing after launch)

With Python's **Tkinter** installed, run `python3 scripts/desktop.py` on macOS/Linux or `py scripts/desktop.py` on Windows. Select a local video, optionally select an SRT, choose a delivery profile and language, and click **Run checks → View results**. The launcher runs the same scanner and opens its offline HTML report; it doesn't upload or rewrite media. Python, FFmpeg and ffprobe are still required. Some Linux distributions package Tkinter separately as `python3-tk`.

In the current source checkout the initial screen has **Try included sample** for a one-click local demo. Normal scans can start without opening **Advanced options** (SRT, stream selection, profile, language).

In **View results**, click a timed finding to see the matching frame from the local export. **Play context ±3s** creates a short local MP4 review clip, using the selected video and audio streams; it uses ffplay if present and otherwise opens the clip in the browser. The frame is rendered with FFmpeg, and the optional clip needs an FFmpeg build with libx264 and AAC support. **Copy time** copies the export-relative timestamp. Findings with matching boundaries are grouped in the desktop preview; all individual detections remain in the full report. Compare with your editing timeline manually if it uses an offset or drop-frame timecode.

Current source checkout (unreleased): **Preview ±3s** plays a silent picture preview inside the results, with pause and scrubbing. Use **With audio** for a separate audio-capable player. The detail shows the requested finding time and the decoded frame time when FFmpeg provides verifiable timing. The results default to open findings; **Show resolved** restores intentional and fixed items. Batch error details appear below the queue; **Retry selected** writes a new report for just that failed source. See the [editorial fixture results](docs/EDITOR_ACCEPTANCE.md) and [18-idea sprint evaluation](docs/SPRINT_EVALUATION_2026_12_06.md).

### Review workflow

- **Audio / captions** shows the real container stream indexes and lets you select one audio track and either an embedded text subtitle track or an external UTF-8 SRT. Check the other audio tracks separately if the delivery contains mixes. Bitmap and burned-in subtitles are not audited.
- The result list groups warnings for the same caption cue. Mark a finding **Open**, **Intentional**, or **Fixed**. Decisions stay in local app data, keyed to the reviewed source bytes and finding; they do not overwrite the report.
- **Timeline timecode** accepts the export's first timecode and the editing timeline frame rate. **Copy time** then copies non-drop timeline timecode. This assumes constant timeline speed; it is not a drop-frame, VFR, or edit-conform service.
- **Compare reports** compares complete, compatible scans only after you confirm the cut and timing did not change. “No longer flagged” still needs human review.
- **Batch queue** scans up to 100 local videos one at a time into distinct report folders. A file error does not stop the queue. It uses default audio and a unique matching external SRT when found.

### Command line

From the extracted project directory, no package installation is necessary:

```bash
python3 -m ymd_preflight "final-video.mp4" --profile vertical-social --srt "captions.srt" --output reports/first-review --language ar
```

On Windows, use `py -m ymd_preflight` if your Python launcher is `py`.

Open `reports/first-review/report.html` in a browser. This report has no external scripts, fonts or services. To install a command:

```bash
python3 -m pip install .
ymd-preflight "final-video.mp4" --output reports/review --language en
```

Available built-in profiles: `general`, `vertical-social`, `landscape`, `square`.
These are **house preferences**, not official YouTube, Instagram, TikTok or broadcast specifications. For example, the vertical profile expects a 9:16 display ratio; the default audio target is -16 LUFS ±2 LU with a -1 dBTP ceiling. Override them for the actual delivery brief:

```bash
python3 -m ymd_preflight "clip.mov" --profile-json examples/custom-profile.json --output reports/custom
```

## Try the reproducible demonstration

The package includes an example report under `examples/demo-report`. Its source is explicitly synthetic: eight seconds of generated test pictures and tone, with a deliberate black interval near 2 seconds, an audio pause, static frames, and caption problems.

Regenerate fresh media and a fresh report:

```bash
python3 scripts/make_demo.py examples/new-media
python3 -m ymd_preflight examples/new-media/synthetic-review.mp4 --profile vertical-social --srt examples/new-media/captions.srt --output reports/demo --fail-on never
```

The deliberately low 360×640 fixture also triggers the default 720-pixel short-edge preference. An alert in this demonstration is expected; it is not a claim about any client's work.

## Help validate it with real-world edits

**Independent editor feedback is welcome.** Please try the tool only on media that you own or are authorized to test. Start with the [8-second synthetic sample](examples/media/synthetic-review.mp4) and its [example report](examples/demo-report/report.html), then follow the [short field-testing checklist](docs/FIELD_TESTING.md). If something is misleading or broken, [open a field-feedback issue](https://github.com/engyousefmd-netizen/ymd-video-preflight/issues/new/choose). You can share timestamps, versions and a synthetic reproducer without sharing customer footage.

The current release is **early-stage**. The original validation used synthetic fixtures on Linux. A later [GitHub Actions run passed on Linux, Windows and macOS](https://github.com/engyousefmd-netizen/ymd-video-preflight/actions/runs/43711109502), although independent real-editor testing remains outstanding. **No independent usage, downloads, or production reliability are claimed.** Track [independent field feedback (open)](https://github.com/engyousefmd-netizen/ymd-video-preflight/issues/1). [Cross-platform testing (#2) is completed](https://github.com/engyousefmd-netizen/ymd-video-preflight/issues/2); the passing workflow is linked above. See the [verification and adoption evidence record](docs/ADOPTION_EVIDENCE.md) for the distinction between tests and external use.

## Automation and exit codes

| Exit | Meaning |
| --- | --- |
| `0` | Reports written; no finding meets `--fail-on` threshold |
| `1` | Reports written; at least one finding meets the threshold |
| `2` | Operational failure, such as unreadable input, missing tool, timeout, or incomplete full scan |

`--fail-on fail` is the default. Use `--fail-on warn` for a stricter review gate, or `--fail-on never` to report findings without returning 1. Operational errors still return 2. A full-scan failure after readable metadata can produce an explicitly failed report.

`--metadata-only` intentionally skips events, loudness and full decoding; it marks the report incomplete. The default full-scan timeout is 300 seconds. For long material, set `--timeout 1800`, for example.

Reports are not overwritten unless `--overwrite` is supplied. Source media, subtitle files, and profile files are protected from report-output collisions. A source SHA-256 is included to identify the reviewed bytes. JSON carries the input filename, not its parent directories.

## Development and verification

```bash
python3 -m unittest discover -s tests -v
```

The suite includes real FFmpeg-generated synthetic fixtures plus parser, subtitle and report checks. Integration tests skip when FFmpeg is unavailable. [GitHub Actions run 43711555916](https://github.com/engyousefmd-netizen/ymd-video-preflight/actions/runs/43711555916) passed its test jobs on Ubuntu (Python 3.10/3.12/3.13), macOS (Python 3.12) and Windows (Python 3.12). See the [validation record](docs/VALIDATION.md). These checks are **not** evidence of independent users or production reliability.

To generate a **current** SHA-256 inventory of tracked source files, run `python3 scripts/source_manifest.py --output MANIFEST.json`. The generated file is intentionally ignored by Git rather than maintained as a stale, manually committed snapshot.

## Scope and project status

This tool provides a focused delivery-report workflow. It does not replace comprehensive audiovisual preservation tools such as [QCTools](https://mediaarea.net/QCTools) or [MediaConch](https://mediaarea.net/MediaConch), nor the underlying [FFmpeg](https://ffmpeg.org/) project. There is no affiliation with these projects or OpenAI.

The initial implementation was prepared with AI assistance and checked with reproducible fixtures. Future maintainers remain responsible for reviewing changes and investigating failures. See [CONTRIBUTING.md](CONTRIBUTING.md), [the roadmap](docs/ROADMAP.md), and [CHANGELOG.md](CHANGELOG.md).

License: [MIT](LICENSE). FFmpeg is a separately installed project under its own license; no FFmpeg binary is distributed here.
