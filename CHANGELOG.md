# Changelog

## Unreleased

- Recover from missing FFmpeg in the portable app without restarting or changing system settings.

## 0.2.3 — 2026-12-06

- Save a self-contained HTML report copy from desktop review without relying on the temporary scan directory or overwriting a file.

- Make the desktop decode time limit configurable and show why an incomplete scan stopped.

- Offer an opt-in caption reading count that excludes attached nonspacing marks. The old code-point threshold remains the default and comparisons guard against mixed rules.

- Keep the decision column and playback clock visible in narrow review windows.

## 0.2.2 — 2026-12-06

- Review findings with arrow keys, Enter for the silent preview and Esc for the still frame.

- Explain that black alerts cover mostly dark frames too. Keep thresholds and existing saved review decisions unchanged.

- Keep the review controls and frame visible at the minimum window size, including during inline playback.

## 0.2.1 — 2026-12-06

Review-focused desktop preview. See [the release notes](docs/RELEASE_NOTES_0.2.1.md).

- Add a clickable bar of timed findings to desktop review, with a repeated click cycling overlapping marks. Untimed or out-of-picture findings remain in the list.

- Put video selection and start first, move optional settings into Advanced options and add one-click sample scanning. The Windows portable smoke check verifies that packaged UI entry point, not just a separate CLI run.

- Add silent in-window visual context with play/pause and scrubbing; retain the separate audio-capable playback path.
- Show decoded frame time separately from finding time when available, default to open findings, and identify tracks and caption scope not checked.
- Expand selected batch error details and retry only a failed export without replacing an existing report.
- Add real editorial acceptance fixtures and an evidence-based evaluation of 18 product ideas.

## 0.2.0 — 2026-12-06

[First Windows x64 portable preview](docs/RELEASE_NOTES_0.2.0.md).

- Add track selection, persisted review decisions, non-drop timeline offsets, same-cut report comparisons, and an isolated multi-export queue.
- Jump from a desktop finding to its decoded local frame; copy export-relative time or play a short context clip.
- Combine coincident media warnings in the desktop preview and add parsed SRT ranges to timed subtitle findings.

- Add an optional Tk desktop launcher for choosing a video and SRT, selecting a profile, and reviewing the real scanner results.

- Bound picture and sound cues to their own selected streams when duration is known, and flag captions that outlast picture even if the soundtrack continues.
- Add a no-install demo entry point for the included synthetic media.
- Put failures and warnings first in the HTML table, add Arabic finding details, and use dBTP for true peak.
- Reject report-output collisions before starting the media scan.

### Earlier documentation and validation work

- Added an explicit, privacy-conscious field-testing guide and GitHub feedback template for early adopters.
- Published the first Linux GitHub Actions validation result and added verified [macOS/Windows/Linux CI coverage](https://github.com/engyousefmd-netizen/ymd-video-preflight/actions/runs/43711109502) (five successful jobs).
- Made the synthetic integration-test filename portable across operating systems.
- Linked genuine, unresolved validation work in GitHub Issues; no external adoption or formal release is implied.

## 0.1.0 — 2026-11-14

Initial prepared source release:

- Local video/audio metadata and full-scan analysis via FFmpeg.
- Timestamped black, silence and freeze review cues.
- Audio loudness/true-peak measurements and editable house profiles.
- UTF-8 SRT checks.
- Self-contained Arabic/English HTML, JSON and Markdown reports.
- Synthetic fixture generator, tests, and documentation.

