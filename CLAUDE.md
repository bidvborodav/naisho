# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

**Naisho** (ないしょ) means "a secret just between us": warm, personal and private. Write the product name as Naisho and the command as `naisho`.

## Goal

Fully offline Ukrainian transcription with speaker diarization on an M1 Pro (16 GB). Output is a timestamped `[HH:MM:SS] Speaker N: …` transcript, optionally SRT and JSON.

Today: a Python CLI with a live progress panel. Next: a native macOS app, so don't invest in more terminal UI.

Plan: `PLAN.md`. Measurements: `docs/` (`speed.md`, `accuracy.md`, `short-chunks.md`, `spike.md`, `validation.md`, `mindmap.md`, `mindmap-retrospective.md`). `docs/poster.png` is the README image.

Live mind map proof of concept: `experiments/mindmap/`, outside the `naisho` package (`docs/mindmap.md`). Run live with `experiments/mindmap/live.sh` (microphone; or a recording played in real time); on 16 GB use `NOTES_MODEL=gemma4:12b`, because Foundation Models cannot load next to Parakeet and gemma4. Foundation Models takes notes every window; a local Ollama model (gemma4:12b) files them into the map every few minutes as typed ideas (claim, decision, action, question, resource, person) whose labels state what was said, and keeps a topic ledger that the note-taker reads.

## Public repository

Everything committed here is public. Never commit recordings, transcripts, text quoted from a recording, real file names, local paths, account names or tokens.

## Commands

```bash
source .venv/bin/activate                 # Python 3.12 venv (uv venv --python 3.12 .venv)
uv pip install -e ".[dev]"
naisho in.m4a --speakers 2            # writes in.txt next to the input
#   --srt --json   also write subtitles / JSON
#   --fast         2x faster speaker detection; speaker labels differ
pytest -q                                 # all tests;  pytest tests/test_segment.py::test_name  for one
ruff format . && ruff check .
```

Models are read from `models/` (override with `NAISHO_MODELS`).

## Code layout

| File | Role | Tests |
|---|---|---|
| `cli.py` | Arguments, stage order, output files; sets offline env vars before model imports | stand-ins for the models |
| `progress.py` | Pure: time estimate, panel title, diarization progress | unit |
| `view.py` | `rich` status panel (stderr), terminal modes, `~` paths | unit |
| `brand.py` | Brand strings and the accent color | through `view.py`, `cli.py` |
| `segment.py`, `render.py` | Pure: chunking, output formats | unit |
| `audio.py` | ffmpeg conversion, `energy_cut`, padding | partly unit |
| `diarize.py`, `transcribe.py` | Model wrappers; use MPS when available | run the CLI |

- Models report progress through an `on_progress(0..1)` callback. Keep display code out of them so the macOS app can reuse them.
- Import `torch` and model libraries inside functions, so the panel appears at once (a test enforces this).
- Never hard-code a brand string or color: take it from `brand.py`.
- Output modes (`status_console`): if stdout is not a terminal, only the Done line is printed. With `NO_COLOR` set there are no escape codes at all, so the panel prints once, at the end.
- Borders must stay aligned at 80 and 120 columns. Kana is double width, so measure with `cell_len`, not `len`.
- There is no start greeting: a short-lived line was unclear (removed 2026-11-29).
- The panel is redrawn over itself, never erased first (erasing made the footer blink). So every column needs a fixed width. `_redraw_in_place` wraps rich's `Live.process_renderables`: recheck it after upgrading rich.
- Anything printed during a run must go through Python's `sys.stderr`, which lets the panel move out of the way. Text written straight to the terminal (as ffmpeg did) gets drawn over.
- There is no stage cache. The 16 kHz WAV lives in a system temporary folder only until it is in memory. A failed run starts over.

## Pipeline (diarize first, then transcribe each turn)

1. **Preprocess**: ffmpeg to mono 16 kHz with `highpass=f=80`. Do not add `loudnorm`: it made pyannote miss real speech.
2. **Diarize**: pyannote `speaker-diarization-community-1` (pyannote.audio ≥4), `num_speakers` when known, using `exclusive_speaker_diarization`. `--fast` raises the segmentation step from 0.1 to 0.2 through a private attribute, so recheck it after upgrading pyannote.
3. **Segment**: merge same-speaker turns with gap <0.5 s, drop turns <0.3 s, split turns into chunks ≤20 s at the lowest-energy point (matches the model's 1–20 s training clips).
4. **Fill gaps**: pyannote leaves real speech uncovered, so stretches ≥0.8 s outside any chunk that are loud enough (≥0.4× median speech rms) are transcribed too, labelled with the previous speaker.
5. **Transcribe** each chunk with `ihnatov-yuri/parakeet-tdt-0.6b-v3-uk` (`AutoModelForTDT`). Chunks under 2 s are padded with silence to 2 s. `max_new_tokens=3000` silences a false `max_length` warning and gave identical text.
6. **Write** `.txt`, plus SRT/JSON on request. Empty chunks are dropped.

Fallback ASR, not built, for audio where Parakeet underperforms: `ihnatov-yuri/whisper-large-v3-turbo-uk` (WhisperKit) or stock Whisper large-v3 (mlx-whisper), with the same diarization.

## One-time setup (online)

Create a Hugging Face account, accept the terms at `hf.co/pyannote/speaker-diarization-community-1`, and supply a token once.

```bash
brew install ffmpeg git-lfs && git lfs install
git clone https://hf.co/pyannote/speaker-diarization-community-1 models/community-1
hf download ihnatov-yuri/parakeet-tdt-0.6b-v3-uk --local-dir models/parakeet-uk
```

Model weights stay out of version control.

## Constraints that shape the code

- **Offline and private**: `HF_HUB_OFFLINE=1` and `PYANNOTE_METRICS_ENABLED=0` (pyannote 4.x telemetry). Load models from local paths, never by hub ID.
- **Always force Ukrainian**. Never use language auto-detect: Whisper drifts into Russian, and Parakeet cannot tell Ukrainian from Russian.
- **Avoid WhisperX and faster-whisper**: CPU-only on Mac.
- **Parakeet UK is not MLX-loadable**: parakeet-mlx needs NeMo-style weights. Use PyTorch/Transformers, the Core ML int8 build (FluidAudio), or the GGUF.
- **FluidAudio silently falls back to stock Parakeet v3** if the custom model folder fails to load. Verify the fine-tune is actually running.
- **16 GB RAM**: run stages sequentially. If MLX is used, cap the cache with `mx.set_cache_limit(1 << 30)`.
- **MPS**: `PYTORCH_ENABLE_MPS_FALLBACK=1` covers missing ops. pyannote on MPS matched CPU output and ran about 9x faster (`docs/spike.md`); recheck on a real file after upgrades. pyannote needs ffmpeg/torchcodec.
- **Whisper fallback settings**: `language="uk"`, `task="transcribe"`, temperature fallback on, `condition_on_previous_text=False`, filter hallucinations such as "Дякую за перегляд".
- Parakeet UK writes numbers as digits, and long-form WER is 0.1–0.7 points worse than short clips. Expect weak results on overlapping speech, surzhyk, strong dialects and noisy far-field audio.

## Performance and accuracy (M1 Pro)

- A run takes about audio length ÷ 8.5; speaker detection is about 60% of it (`docs/speed.md`). The estimate constants are in `progress.py`.
- Disagreement with a Whisper reference: 26.8% (plain windows 25.1%). Whisper is itself unreliable, so this ranks variants but is not true WER (`docs/accuracy.md`). Score with one global alignment, never per-minute bins. A manual reference transcript is still missing.
