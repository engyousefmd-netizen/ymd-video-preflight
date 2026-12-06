# Open-footage QA: near-black is not the same as blank

## Sample and method

Source: [Sintel trailer, W3C's media demonstration](https://www.w3.org/2010/05/video/mediaevents.html), from the [Blender Foundation's Sintel project](https://studio.blender.org/projects/sintel/). Test media: [854×480 H.264 + AAC, 52.208 seconds](https://media.w3.org/2010/05/sintel/trailer.mp4). Original SHA-256: `b670602fa00934ca27c4351bb0efe7ea7a07fae57284e44226025eeed7c51254`. No media is redistributed in this repository. This is a maintainer test on a released edit, not independent editor feedback.

Start with the original file. Create two copies (leave original audio intact) inserting 13 black frames from 25.000 s in both; add a small white corner mark to the second. The mark models a visible timecode/overlay on an export whose underlying picture is missing. Observed below with FFmpeg 7.1.5. Verify the raw timestamps in `report.json`. The configured 0.5-second minimum is unchanged.

```bash
ffmpeg -i original.mp4 -vf "drawbox=x=0:y=0:w=iw:h=ih:color=black:t=fill:enable='between(t,25,25.5)'" \
  -c:v libx264 -crf 20 -preset veryfast -c:a copy black-insert.mp4
ffmpeg -i original.mp4 -vf "drawbox=x=0:y=0:w=iw:h=ih:color=black:t=fill:enable='between(t,25,25.5)',drawbox=x=12:y=12:w=64:h=20:color=white:t=fill:enable='between(t,25,25.5)'" \
  -c:v libx264 -crf 20 -preset veryfast -c:a copy black-with-marker.mp4
printf '%s\n' '{"name":"blank-only-test","black_picture_ratio":0.999,"black_pixel_threshold":0.02}' > blank-only.json
python -m ymd_preflight black-with-marker.mp4 --output qc-general --fail-on never
python -m ymd_preflight black-with-marker.mp4 --profile-json blank-only.json --output qc-strict --fail-on never
```

## Observed result

| Case | Default: 98% dark pixels, threshold 0.10 | Experimental tighter rule: 99.9%, threshold 0.02 |
| --- | --- | --- |
| Original | Seven dark-interval cues. Sampled frames included deliberate titles, fades, and near-black action. | Three cues. Several reviewed intentional titles/dark shots no longer flagged. |
| Added uniformly black frames | One new cue, 25.0000–25.5417 s. | Same added cue. |
| Added black picture with a small white corner marker | Cue stays visible, 25.0000–25.5417 s. | No cue at the known defect. |

A separate insertion at 12 s directly beside existing near-black footage extended the existing cue rather than creating a second one. Intervals should not be counted as independent editorial errors. The review label should explain what was measured so an editor can decide what to do, not treat a dark frame as a failed delivery.

**Decision:** retain sensitivity and stable timestamps, clarify wording in the reports and desktop details, and let editors dismiss intentional intervals. Do not make the stricter rule a default based on this one clip. The next experiment should measure how often real testers dismiss intentional cues or miss buried dark/black defects.
