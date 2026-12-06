# YMD Video Preflight v0.2.2 · review usability patch

- Keep preview controls and the whole decoded frame visible at the supported minimum window size during silent playback. The old compact-window workaround was to maximize the window.
- From the findings list, use the arrow keys to move, Enter to play or pause the silent preview, and Esc to return to the still frame. No shortcut changes review decisions.
- Clarify that dark-frame alerts can include intentional titles and fades. Detection thresholds, timing and previously stored review decisions are unchanged. [Repeatable open-footage QA](https://github.com/engyousefmd-netizen/ymd-video-preflight/blob/v0.2.2/docs/OPEN_FOOTAGE_QA.md) documents why a stricter threshold was not adopted.

The unsigned Windows x64 portable ZIP includes the local graphical app and a sample. Install FFmpeg/ffprobe separately; no Python install is required for this Windows ZIP. macOS and Linux use the source. [Windows quick start](https://github.com/engyousefmd-netizen/ymd-video-preflight/blob/v0.2.2/docs/PORTABLE.md) · [Report real editor feedback](https://github.com/engyousefmd-netizen/ymd-video-preflight/issues/1).
