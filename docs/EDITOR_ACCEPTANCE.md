# Editorial acceptance: controlled media

Run `python -m unittest discover -s tests -p test_editor_acceptance.py -v` with
FFmpeg and FFprobe installed. The fixture creates a six-second, 25 fps
YUV/PCM source and losslessly packages it in Matroska. Boundaries are known from
frame and sample counts, not inferred from the scan. No client media is used.

| Test moment | Defined input | Observed on FFmpeg 7.1.5 |
|---|---|---|
| Dark moving pattern | Luma 28/52, moving every frame | No extra black or freeze flag |
| Brief visual dip | True black 1.00–1.24 s | No sustained black flag |
| Interior black | 2.40–3.28 s | 2.40–3.28 s |
| Black to the final frame (Matroska; video end unavailable) | 5.20–6.00 s | 5.20–5.96 s |
| 13-frame black tail (MOV; video ends at 6 s, audio ends at 7 s) | 5.48–6.00 s | 5.48–6.00 s |
| Same MOV, but final frame is nonblack | 5.48–5.96 s | No sustained black flag |
| Short intentional audio pause | 1.00–1.25 s | No sustained silence flag |
| Interior silence | 2.50–3.60 s | 2.50–3.60 s |
| Silence through end | 4.95–6.00 s | 4.95–6.00 s |

The input SHA-256 was unchanged after scanning. The test accommodates one
frame of EOF black endpoint variation in the Matroska fixture because the
selected video end is unavailable and FFmpeg may give the last frame
timestamp rather than the exclusive endpoint. When the selected video end is
known, an unmatched black-start metadata marker corroborated by the FFmpeg
summary distinguishes EOF from an actual nonblack frame, allowing the report
to use the selected video end without extending to the longer audio track.

**Known limitations:** Changing only the moving pattern's lighter luma from 52
to 34 made the entire image fall under the default black-level threshold.
FFmpeg reported it as black even while it was moving. These are review cues,
not conclusions about whether a creative choice is wrong. If the selected
video duration is unknown, a near-threshold black tail can still be missed;
check the clip end manually. This is a deterministic synthetic smoke test,
not real-world accuracy or adoption evidence.
