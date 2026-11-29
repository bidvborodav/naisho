# Speed (M1 Pro 16 GB), 2026-11-29

Measured before the live progress change; the models and their default settings are unchanged by it.

## Full runs

| Audio | Convert | Speaker detection | Transcription | Total |
|---|---|---|---|---|
| 26 min | 3 s | 1:45 | 1:06 | 2:54 |
| 55 min | 7 s | 3:44 | 2:13 | 6:04 |
| 64 min | 8 s | 4:23 | 3:05 | 7:36 |

Times come from file timestamps and exclude startup. Stage times include model loading. Overall: 8.4–9.1x real time.

## Inside speaker detection (5-min clip)

- Voice embeddings take about 90% of the time, segmentation most of the rest.
- `embedding_batch_size`: 8–64 made no meaningful difference (same turns); 128 was 10x slower. Keep 32.

## `--fast` (segmentation step 0.2 instead of 0.1)

| Test | Speed-up of speaker detection | Compared with the default |
|---|---|---|
| 5 min, 2 speakers | 2x | 4.3% of frames labelled differently |
| 64 min, automatic speaker count | about 2x (129 s without model loading, 263 s with it for the default) | 19.2% of speech frames given a different speaker; 9 speakers found instead of 11 |

The 5-min figure counts speech/silence differences too. Neither test has a reference, so these show how much results change, not which are better. A step of 0.3 was 2.9x faster on the clip but was not tested on a full file.

## Memory

A 5-min run peaked at 6.0 GB memory footprint (1.6 GB resident set); the footprint is the larger figure on this machine.
