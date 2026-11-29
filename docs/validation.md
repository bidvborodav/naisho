# Validation (M5), M1 Pro 16 GB, 2026-11-03

Input: 42-min, 48 kHz stereo m4a, `--speakers 2`, cold start.

| Metric | Result |
|---|---|
| Wall time | 5.5 min (7.6x real time); 90 min ≈ 12 min |
| Peak RSS | 1.0 GB |
| Chunks | 426 (median 3.0 s, max 19.4 s) |
| Speaker split | 207 / 219 lines, no stray third speaker |
| Russian-only letters (ы э ъ ё) | 2 lines |
| Empty-text chunks | 14, now filtered by the CLI |

## Not yet verified
- Word accuracy: needs a 5-min manual reference transcript.
- Very short backchannel chunks are the weakest output. Per-turn chunks are shorter than the 20 s windows used in the spike, which gave cleaner text on the same audio.
- Speaker attribution near overlaps is unchecked.
