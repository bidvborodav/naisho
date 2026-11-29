# Short-chunk quality (2026-11-03)

Problem: of 426 chunks in the 42-min test file, 153 were under 2 s. Parakeet UK was trained on 1–20 s clips and, on very short ones, produced English fillers and invented words.

## Method (proxy, not ground truth)
Reference = the same audio transcribed in plain 20 s windows. For each chunk, "supported" = share of its words that also appear in the reference windows covering it. This measures agreement between two decodes, not correctness. It does rank variants, but a manual reference transcript is still needed for real WER.

## Result: centre short chunks in silence up to 2.0 s
Chunks under 3 s (209 of them):

| Pad target | Supported words | Fillers-only lines |
|---|---|---|
| none | 65.7% | 37 |
| 1.5 s | 69.4% | 15 |
| **2.0 s** | **71.5%** | 15 |
| 2.5 s | 68.6% | 20 |
| 3.0 s | 66.8% | 24 |

Whole file, before → after: 89.1% → 89.9% overall, 57.8% → 66.8% on chunks under 2 s. Empty-output chunks rise slightly (14 → 18): padding turns some fillers into silence, which the CLI drops.

Implemented as `audio.pad_to` (`MIN_SECONDS = 2.0` in `transcribe.py`).

## Still weak
- Some words get worse when padded; the gains are statistical, not per-chunk.
- Not tried: transcribing with neighbouring real audio as context (risks pulling in the other speaker), or merging very short chunks across speakers.
