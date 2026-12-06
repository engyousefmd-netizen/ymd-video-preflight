# YMD Video Preflight v0.2.3 · review and caption workflow preview

- **Keep the report:** Save a self-contained HTML copy from desktop review. Existing files are not replaced; source media and local review decisions are not included.
- **Caption counts:** Optionally exclude attached nonspacing marks, such as Arabic tashkeel, from the reading-rate and length estimates. The legacy default remains; both reports must use the same active rule for a before/after comparison.
- **Time limits:** Keep five minutes as the decode default or select 15 or 30 minutes. When a batch export times out, increase the limit and retry just that export. A timeout is never a complete scan.
- **Small windows:** Keep the review decision column and the silent preview's clock visible.

This is a testing preview, not a delivery certification. [Windows setup and checksum](https://github.com/engyousefmd-netizen/ymd-video-preflight/blob/v0.2.3/docs/PORTABLE.md) · [Editor feedback](https://github.com/engyousefmd-netizen/ymd-video-preflight/issues/1). Windows x64 portable is unsigned and needs separate FFmpeg/ffprobe. macOS and Linux use the source; no signed Mac installer is supplied.
