# Accuracy vs the Whisper reference (2026-11-03)

Reference: a Whisper transcript of the 42-min test file. **It is not ground truth**: it opens with garbage, loops on a repeated phrase, and drops whole sentences. Every number below is *disagreement with Whisper* (word error rate, one global alignment, punctuation and case ignored). It ranks variants; it does not give true WER. A manual transcript is still needed for that.

## Metric pitfall
Scoring per minute (binning text by start time) inflated our error to ~43%, because a 15 s chunk starting at 0:50 lands in the wrong minute. Plain 20 s windows line up with minutes and looked 13 points better. Global alignment shows the real gap was ~4 points. Use global alignment.

## Results
| Variant | vs Whisper |
|---|---|
| Plain 20 s windows, no diarization (upper bound for ASR alone) | 25.1% |
| Diarize-first, `loudnorm` (original) | 29.5% |
| Diarize-first, no `loudnorm` | 29.0% |
| **+ transcribe uncovered gaps (current)** | **26.8%** |

## What was wrong
- Pyannote leaves real speech out of its turns: in one 22 s stretch of speech only 1.5 s was covered. About 590 s of 2523 s was marked non-speech.
- `loudnorm` made it worse on this audio: on a 110 s excerpt it detected 58 s of speech vs 71 s with plain mono. It is dropped; only `highpass=f=80` remains. Whole-file effect is small (29.5 → 29.0), the targeted stretch improved 1.5 → ~10 s covered.
- Not the cause: the `exclusive` output (same coverage as regular), stereo phase cancellation (mono level is sane), word-edge clipping (0.15/0.3 s margins changed nothing), backchannels (dropping them changed nothing).

## Fix: gap filling
`find_gaps` finds stretches ≥0.8 s not covered by any chunk. Those with rms ≥ 0.4× the median speech-chunk rms are transcribed and labelled with the previous chunk's speaker (0.3–0.5× was flat; see sweep). This recovered ~170 words of real speech.

## Known limits
- Gap text takes the previous speaker's label, so it can be wrong at speaker changes.
- Leading non-speech can still yield a stray word.
- Remaining ~1.7 points to the 25.1% ceiling is speech pyannote and the energy gate both miss.
- Measured on one recording with `--speakers 2`.
