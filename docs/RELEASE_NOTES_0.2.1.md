# YMD Video Preflight v0.2.1 · desktop review preview

A faster route from an export to the frame that needs a look.

- **Start:** choose a video and run checks, or scan the included sample in one click. Profiles, external SRT, and track selection remain under Advanced options.
- **Review:** click the list or the new marker strip to jump to a timed finding; click a shared marker again to cycle nearby flags. Preview the nearby seconds silently in the same window or use the separate audio path. The finding time and decoded frame time are shown separately.
- **Triage:** see open findings first, display resolved findings when needed, and review scan scope. In a batch, read the full failure reason and retry only the affected export.
- **Accuracy:** boundary handling was exercised with synthetic editorial fixtures. For example, the scanner now catches a short black tail when the selected picture's end is known, without counting audio-only tail as picture.

[Windows x64 quick start](https://github.com/engyousefmd-netizen/ymd-video-preflight/blob/v0.2.1/docs/PORTABLE.md). Extract the full unsigned ZIP and install FFmpeg/ffprobe separately. macOS and Linux use the source distribution. The portable CI opens the packaged Tk UI and runs its included sample through the actual frozen scanner.

This is not a delivery certification. Dark but valid frames may still flag, only selected tracks are analyzed, and burned-in text is not checked. [Independent tester notes are welcome](https://github.com/engyousefmd-netizen/ymd-video-preflight/issues/1). Do not share client footage.
