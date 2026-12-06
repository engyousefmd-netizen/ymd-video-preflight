# Maintenance, validation and adoption evidence

**Project:** YMD Video Preflight · MIT-licensed public prerelease · Python/FFmpeg CLI and desktop UI

This page is an auditable record of **observed maintenance and verification**, separate from plans or aspirations. It does not imply certification, customer adoption or eligibility for any funding program.

## Verified maintenance and validation (reviewed 2026-12-06)

| Category | Evidence | What can reasonably be claimed |
| --- | --- | --- |
| Public source and license | [Repository](https://github.com/engyousefmd-netizen/ymd-video-preflight), [MIT license](../LICENSE) | Source is publicly inspectable and open-source licensed |
| Implementation and examples | [CLI](../ymd_preflight/cli.py), [synthetic demo](../examples/demo-report/report.html), [checks](CHECKS.md) | Local scan/review is available through CLI and desktop; batch added in v0.2.0 |
| Test validation | [v0.2.0 main CI](https://github.com/engyousefmd-netizen/ymd-video-preflight/actions/runs/47603653457), [test design](VALIDATION.md) | Automated checks passed on Linux, macOS, Windows; packaged Windows Tk launch and real sample scan passed |
| Release management | [v0.2.0 prerelease](https://github.com/engyousefmd-netizen/ymd-video-preflight/releases/tag/v0.2.0) | Windows x64 portable ZIP and its checksum were published and downloaded for integrity checking; FFmpeg is separate; macOS uses source |
| Issue triage and maintenance | [Issue #2 (closed)](https://github.com/engyousefmd-netizen/ymd-video-preflight/issues/2), [fix PR #3 (merged)](https://github.com/engyousefmd-netizen/ymd-video-preflight/pull/3) | Observed early triage; later [PR #9](https://github.com/engyousefmd-netizen/ymd-video-preflight/pull/9) documents a reproduced EOF-black miss and verified fix in current source, not in the v0.2.0 download |
| Independent real-world adoption | [Field-testing issue #1 (open)](https://github.com/engyousefmd-netizen/ymd-video-preflight/issues/1) | **Not yet established**; a request for volunteers is not evidence of users |

## Maintainer change log with evidence

- **First-run usability**: [PR #10](https://github.com/engyousefmd-netizen/ymd-video-preflight/pull/10) and [CI run](https://github.com/engyousefmd-netizen/ymd-video-preflight/actions/runs/47604597663). One-click synthetic sample and optional advanced inputs; packaged Windows UI sample and separate CLI scan both verified. These changes are current source, not changes to the old ZIP.
- **Review accuracy**: [PR #9](https://github.com/engyousefmd-netizen/ymd-video-preflight/pull/9) and [CI run](https://github.com/engyousefmd-netizen/ymd-video-preflight/actions/runs/47604365082). Includes timed frame evidence, open-only filtering, silent inline context and a real 0.52-second black tail regression fix. Review decisions were verified in the desktop path; audio can still open in a separate player. No claim of testing private client media.

## What is not established

- Main-branch or release CI tests are maintainer-run, not proof of real-world adoption.
- The [editorial acceptance fixtures](EDITOR_ACCEPTANCE.md) use real FFmpeg with synthetic media. They document known cases and limitations rather than certify every export.
- No independent editor report or measured time saving is being claimed. Record the first outside result only when it can be verified and the reporter consents.

## Safe opt-in field test

1. Ask an editor whether they **want** to try the tool; do not add people to a mailing list, upload their media, or publish their identity without consent.
2. Invite them to run the [five-minute test](FIELD_TESTING.md) on the synthetic clip first, then on their own or explicitly authorized footage if they choose.
3. Request a reproducible, permission-safe [field report](https://github.com/engyousefmd-netizen/ymd-video-preflight/issues/new/choose) with OS/Python/FFmpeg versions, command/profile, helpful flags, false alarms and missed issues. **Negative feedback is welcome.**
4. Triage the report publicly, reproduce with a synthetic sample if possible, and link any fix PR and passing CI result.
5. Update adoption claims here **only after** verified independent reports exist. Never equate requested testers, CI runs, GitHub stars or synthetic fixtures with actual adoption.

## Practical early milestone — not a current result

- Seek three **independent, consenting** field reports from different editors.
- Record examples of false positives and negatives without publishing client material.
- Resolve at least one genuine user-discovered problem with a reviewable test and change, if a reproducible problem is found.
- Measure useful adoption only when there is independently verifiable evidence. Do not manufacture downloads, stars, testimonials or usage numbers.

## Scope and limitations

The tool does not replace human review, transcribe speech, verify subtitles' meaning or detect every defect. It only processes local files. See [CHECKS.md](CHECKS.md) and [VALIDATION.md](VALIDATION.md) for coverage and limits.
