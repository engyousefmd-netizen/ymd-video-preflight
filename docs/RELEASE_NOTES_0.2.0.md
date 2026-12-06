# YMD Video Preflight v0.2.0 · editor beta

Local, read-only video delivery checks. This prerelease is intended for practical editor feedback, not a delivery certification.

- The **Windows x64 portable ZIP** contains a ready-to-open desktop app and a synthetic demonstration, with no separate Python install. FFmpeg/ffprobe remain separate. Follow [the portable quick start](https://github.com/engyousefmd-netizen/ymd-video-preflight/blob/v0.2.0/docs/PORTABLE.md).
- The source ZIP remains available to developers and macOS/Linux users; Python and FFmpeg are required for a source checkout.
- This version adds desktop tracks, embedded text caption review, grouped subtitle warnings, review decisions, timeline copy, two-report comparison, and a batch queue. The desktop supports click-to-frame and local playback context. Results are technical review cues, not a substitute for reviewing the video.

Windows packaging is gated on CI opening the actual bundled app and scanning known media without modifying it. No client video is required. We welcome independent editors' opt-in findings, including false positives and usability issues. Do not share client footage. See the [field-testing guide](https://github.com/engyousefmd-netizen/ymd-video-preflight/blob/v0.2.0/docs/FIELD_TESTING.md).
