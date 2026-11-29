# PLAN

Goal: `naisho in.m4a` → offline Ukrainian transcript with speakers. See CLAUDE.md for pipeline, layout and constraints.

## Principles
- Smallest thing that works: one CLI, one ASR backend (Parakeet UK via Transformers), one diarizer (pyannote community-1).
- Pure logic is separate from model code so it can be unit-tested without models.
- Progress reporting is separate from its display.

## Done
1. **Pipeline** (`feat/pipeline`): spike, segmenting, output formats, CLI, validation on a 42-min file (`docs/spike.md`, `docs/validation.md`), accuracy pass (`docs/accuracy.md`), short-chunk padding (`docs/short-chunks.md`).
2. **Live progress CLI** (`feat/live-progress`): status panel with time estimate, `.txt` only by default (`--srt`, `--json`), no work folder, `--fast`, no warning noise. Checked on a real run on 2026-11-29.

3. **Rebrand** (`feat/naisho-rebrand`): locoWhyspr is now Naisho (ないしょ). Command `naisho`, package `naisho/`, variable `NAISHO_MODELS`. The old names are not kept as aliases.

## README poster (`docs/readme-poster`)
Add `docs/poster.png` under the README title, 560 px wide, with alt text. No code changes.

## Public release audit
The repository is public.
- No local paths, account names, recording names or text taken from recordings.
- `.gitignore` covers recordings, transcripts, secrets and local tool folders.
- Published as one clean commit; earlier history stays local.

## Done: micro branding (`feat/naisho-branding`)
Looks only: transcription, options and output files do not change.
1. `brand.py`: every brand string and color.
2. Panel: kana title, file name cut with "…" to fit, "stays on this Mac" subtitle, vermilion check marks, neutral bars.
3. No start greeting (tried, then removed as unclear). The panel appears at once.
4. Done line writes the home folder as `~`.
5. `--help` and `--version` start with the brand header.
6. stdout not a terminal: only the Done line. `NO_COLOR`: no escape codes, so the panel prints once, at the end.
7. README "How it works" step 2.

Checks: tests first, then real runs on a copy of a recording at 80 and 120 columns, with `NO_COLOR`, and redirected.

Fixed after the first review: the footer blinked (rich erased the panel before each redraw), and ffmpeg's error messages could collide with the panel. Verified on 2026-11-29: real runs at 80 and 120 columns, with `NO_COLOR` and redirected; the transcript matched the previous version's.

## Decisions
- No TUI: a native macOS app is next.
- No stage cache: a failed run starts over. This also avoids stale results after changing `--speakers`.
- `--fast` is opt-in: labels differ from the default, and there is no reference to say which is right.
- Fallback ASR (Whisper) is not built. Add it only if Parakeet fails on real audio.
- No Core ML/ANE work for the CLI: PyTorch/MPS is fast enough.

## Next
- Native macOS app: design in `docs/macos-app.md`. Pure Swift on macOS 27, FluidAudio Core ML. Models download on demand from a catalog that ships with the app (pinned revisions, SHA-256 checked); a language is one catalog entry. A Core ML spike checks it against the Python pipeline first.

## Open
- Word accuracy against a manual 5-min reference transcript.
- Confirm on one file that the default transcript matches the `feat/pipeline` version.
- Time a `--fast` run end to end; its estimate (audio ÷ 12) is projected.

## Setup actions
- One time: accept the pyannote gated terms on Hugging Face and provide a token.
