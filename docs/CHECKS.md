# Checks and limits

| Check | Method | Interpretation |
| --- | --- | --- |
| Metadata | ffprobe selected primary streams | Encoded size, displayed orientation/SAR, average frame rate, codecs and duration |
| Black | FFmpeg `blackdetect` | Mostly dark pictures meeting configured pixel/area/duration thresholds; [titles/fades can trigger a cue](OPEN_FOOTAGE_QA.md) |
| Silence | FFmpeg `silencedetect` | Combined audio below the configured noise floor for the configured duration |
| Freeze | FFmpeg `freezedetect` | Picture changes below the configured threshold, including intentional stills |
| Loudness | FFmpeg `loudnorm`, **input** statistics | Integrated LUFS, true peak and loudness range; original file is not normalized |
| Captions | UTF-8 SRT parser | Syntax, interval order/overlap, video boundary, line length and approximate character rate |
| Decode | Full selected-stream decode plus recognized error messages | A useful integrity screen, not proof of flawless media |

The current version analyzes one media file per invocation. Only the selected primary audio and non-cover-art video stream are scanned. Other language tracks, embedded captions and alternate streams need separate review.

Timestamps are FFmpeg's timeline values. Rotated video and sample aspect ratio are included in the display-ratio check. Non-right-angle rotation is flagged because a precise bounding box is not modeled. Average frame rate does not establish constant frame rate. Stream-duration difference does not establish audio/video synchronization.

Silence and freeze intervals still open at EOF are closed using the available media duration. Missing duration limits end-of-file and caption-boundary checks. Very short clips, silence or noise can yield non-finite loudness values; those become explicit missing measurements rather than JSON Infinity or a pass.

SRT reading rate counts visible text characters after simple markup removal. This is not a calibrated reading model for Arabic diacritics, emoji or grapheme clusters. A caption flag is a review aid.

## Thresholds are project preferences

The bundled defaults are editable examples, not platform or accessibility standards. Use the delivery brief to set a profile. Do not claim that this report certifies a file for publication.

### Optional count for shaped captions

The default length and reading-speed checks still count Unicode code points.
If your house rule does not count attached nonspacing or enclosing marks (e.g.
Arabic tashkeel or a decomposed Latin accent), opt in under **Advanced options →
Audio / captions** or pass `--subtitle-count-mode ignore-combining-marks` in
the CLI. The same setting applies to external SRT and selected embedded text.
The original text, spacing, punctuation, and timestamps are not modified. A
standalone mark is still counted. This narrow rule is not a full implementation
of [Unicode grapheme segmentation](https://www.unicode.org/reports/tr29/) or a
measurement of rendered subtitle width. It does not certify a platform's rules.

In the same 0.800 s cue, `مُرَاجَعَةُ الفِيدْيُو` counts as 22 code points
(27.5/s) or 14 with attached marks excluded (17.5/s). At the sample threshold
of 20/s only the default flags excessive speed. The report records the method;
compare before/after using the same method so a rule change is not mislabeled
a subtitle edit.

### Large exports and decoder limits

A full decode has a five-minute default ceiling. The desktop's **Advanced options →
Scan time limit** can select 15 or 30 minutes per export, including when scanning
a queue. CLI comparisons: rerun with `--timeout 900` or `--timeout 1800` as
appropriate. A timeout is an **incomplete scan**, never a clean bill. The
desktop shows the reported timeout reason while keeping any partial report
accessible. After choosing a longer limit, **Retry selected** can rescan just the
affected queue item without changing other entries or their checks. The chosen limit does not change the checks or measure elapsed
editing time. Initial probing and total batch supervision also have bounds.

## Upstream documentation

- [FFmpeg filters](https://ffmpeg.org/ffmpeg-filters.html): `blackdetect`, `freezedetect`, `silencedetect`, `loudnorm`.
- [ffprobe documentation](https://ffmpeg.org/ffprobe.html).
- [FFmpeg license and legal information](https://ffmpeg.org/legal.html).

The implementation invokes installed executables. No upstream binary is copied into this source package.

### Timeline boundaries

When a selected video's known end differs from the end of its container (for
example, audio runs longer than picture), black/freeze intervals and external
SRT boundaries are limited to the selected picture. Silence uses the selected
audio end. When the corresponding stream duration is not exposed, the report
falls back to the available container duration; without either it does not
invent an endpoint for an open detection. These timestamps are FFmpeg review
cues, not an editor's sequence timecode.
