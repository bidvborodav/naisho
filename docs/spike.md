# Spike results (M1 Pro 16 GB)

## ASR: Parakeet UK v3, Transformers, 20 s chunks, 5-min clip (2026-11-03)
| Device | Speed | Peak RSS |
|---|---|---|
| MPS | 26.3x real time (90 min ≈ 3.5 min) | 0.6 GB |
| CPU | 10.6x real time | 3.2 GB |

- `AutoModelForTDT` loads the local fine-tune. Output is correct Ukrainian with punctuation; MPS and CPU text matched on the first three chunks.
- `librosa` is required by the Parakeet feature extractor and is now a dependency.
- Swift/FluidAudio is not needed for speed. Revisit only if quality or memory becomes a problem.

## Diarization: pyannote community-1, `num_speakers=2`, same 5-min clip
| Device | Speed | Peak RSS | Turns |
|---|---|---|---|
| MPS | 13.2x real time (90 min ≈ 7 min) | 1.2 GB | 76 |
| CPU | 1.4x real time (90 min ≈ 64 min) | 3.7 GB | 77 |

- MPS and CPU agree on 100% of speech frames (0.05 s grid), with identical speaker labels. MPS is safe to use.
- Speaker split on the clip: 156 s vs 65 s, plausible for this clip.
- Exclusive diarization can emit turns longer than 20 s (longest 24 s), so the segmenter's split step is needed.

## Verdict: go
Estimated total for a 90-min file: about 7 min diarization + 3.5 min ASR, under 2 GB RAM. Run the stages sequentially. No M1 Pro end-to-end measurement yet; M5 will confirm.
