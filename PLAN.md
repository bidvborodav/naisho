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

## Live mind map POC (`feat/live-mindmap-poc`)
Question: can a mind map be built from live transcription, updated every 30–60 s, fully on device?
Lives in `experiments/mindmap/`; the `naisho` package does not change.

Flow: two loops. Details, numbers and dead ends: `docs/mindmap.md`.
1. `feed.py`: plays a recording as if it were a microphone. Windows of about 45 s cut at the quietest point, transcribed by Parakeet. No speakers: pyannote needs the whole file.
2. `notes.swift` (fast loop, every window): Foundation Models writes short English notes. Ollama is the fallback when it refuses or fails.
3. `replan.py` (slow loop, every ~4.5 min): gemma4:12b sees the whole map and places each new note (theme, existing or new idea, or skip). Limits of 10 themes and 8 ideas per theme, enforced by small merge calls.
4. `viewer.html`: map + topic ribbon, time slider, live polling.

Status (2026-11-30): POC finished; retrospective and next steps in `docs/mindmap-retrospective.md`. Live works from the microphone with 1.5–3 min lag. Iteration 3: 3 found, 5 partly, 2 missing against the reference (was 1 / 8 / 1). Earlier: mechanics work on the 64-minute recording (159 of 161 notes filed, ~44 s per update, no stale map). Theme quality is below a reference map made from the full transcript: themes freeze early and merges get vague.

### Iteration 2: richer input
The notes lost meaning between windows (the same subject was described differently each time), and the map model saw only labels. Add, in this order:
1. **Topic ledger** (`ledger.json`): after each map update, one extra call writes 1–2 English sentences and key terms per theme, plus the subject being discussed now. Both loops read it: the note-taker gets it as context, and the map model sees each theme's summary.
2. **Original excerpts**: the map model gets each window's Ukrainian text next to its English notes.
3. **Glossary**: the ledger keeps one spelling per recurring name, with how speech recognition heard it; the note-taker uses those spellings.
4. **Continuity**: the note-taker says whether a window continues the previous subject.

Test: both loops in turns as they would run live (notes for 6 windows with the current ledger, then a map update), on the 64-minute recording with gemma4:12b. Score against the reference map by minute overlap per reference theme, and by reading.

Later: re-derive themes every ~15 min from all ideas; split full themes instead of merging.

### Iteration 3: node types and labels that say what was said
A review of iteration 2: every node was an "idea", so "share the repo" weighed the same as a passing opinion, and labels were headings ("architecture of AI agents") while the claims stayed in the ledger.
1. **Note types**: the note-taker marks each note as a claim, decision, action (with owner), question, resource (repo, tool, document) or person (who someone is and what they work on).
2. **Typed ideas**: an idea has one type. In code, a note only joins an idea of its own type; otherwise it becomes a new idea. Merges stay within one type.
3. **Statement labels**: a new idea's label states what was said and makes sense on its own. Each idea keeps its notes' sentences for the detail panel.
4. **Viewer**: a type mark on every idea; the detail panel lists each idea's notes and the action owner.
5. **Ledger, incremental**: the full rewrite slowed updates to 290 s and its summaries drifted to the latest notes. Now one call sees only the themes this update touched, extends their summaries and adds terms; code merges it into the ledger. The glossary only grows, and a heard-as form is kept only if it occurs in the transcript text.
6. **Ukrainian theme names**, checked in code: a new theme name without Cyrillic is translated by one small call.
8. **Live** (done): `feed.py --mic` (ffmpeg, windows cut at quiet moments, no audio saved), `replan.py --follow` (each update takes every window that arrived), `live.sh` (feed, map loop, viewer; Ctrl-C ends with a final update). Metrics: lag and prompt tokens per call. On 16 GB, Foundation Models fails live, so notes come from gemma4:12b (`NOTES_MODEL`).
   Next: make gemma4:12b notes the live default, calibrate the decision type, cut the 2–3.5 min lag (notes for a batch in one call).
7. **Details on selection** (after review): the ledger call also writes one Ukrainian key point per theme. Selecting a theme shows its key point; selecting an idea shows its statement, type, minutes, owner, notes and the theme's key point. The map itself stays at themes and ideas.

Test: the same 64-minute run and minute-overlap score, plus counts per type and a read of the labels.

## Decisions
- No TUI: a native macOS app is next.
- No stage cache: a failed run starts over. This also avoids stale results after changing `--speakers`.
- `--fast` is opt-in: labels differ from the default, and there is no reference to say which is right.
- Fallback ASR (Whisper) is not built. Add it only if Parakeet fails on real audio.
- No Core ML/ANE work for the CLI: PyTorch/MPS is fast enough.

## Next
- Native macOS app. Needs its own design before any code.

## Open
- Word accuracy against a manual 5-min reference transcript.
- Confirm on one file that the default transcript matches the `feat/pipeline` version.
- Time a `--fast` run end to end; its estimate (audio ÷ 12) is projected.

## Setup actions
- One time: accept the pyannote gated terms on Hugging Face and provide a token.
