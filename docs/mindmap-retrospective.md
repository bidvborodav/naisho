# Live mind map: retrospective of the proof of concept

Branch `feat/live-mindmap-poc`, November 2026. Details, numbers per run and prompts: `docs/mindmap.md`. Code: `experiments/mindmap/`.

## The question and the answer

**Question:** can Naisho draw a mind map of a conversation while it happens, fully on device (M1 Pro, 16 GB), from Ukrainian speech?

**Answer:** yes, with limits.
- It works end to end from the microphone. The map is useful: themes, typed ideas that state what was said, a people branch, and the original words behind every idea.
- On this machine it trails the speech by 1.5–3 minutes, short of the 30–60 s first aimed for.
- Against a map made from the full transcript, the best run recovered 3 of 10 themes fully and 5 partly.
- The limit is the hardware more than the method. One 12B model and the speech recognizer compete for the same GPU, CPU and memory.

## What was built

```
microphone ─► feed.py ─────────► notes.swift ───────────► replan.py ───────────► viewer.html
(ffmpeg)      Parakeet, ~45 s     notes per window         places notes in the     map, topic ribbon,
              windows cut at      (Foundation Models, or   map every ~4 windows;   details on selection
              quiet moments       an Ollama model live)    topic ledger            (served locally)
```

- `live.sh` runs everything: microphone or a recording played in real time, output to `~/naisho-live/<date_time>/`, viewer in the browser. Ctrl-C ends the meeting and makes a final update. Audio is never saved.
- **Two loops.** A fast one writes notes per window and never touches the map. A slow one files the notes into the map.
- **Placement, not rewriting.** The map model answers "theme, idea number or new, label" for each note, and code applies it. The answer stays small however big the map gets.
- **Limits checked in code:** 10 themes, 8 ideas per theme, enforced by merge calls. Types, the people theme, Cyrillic theme names and glossary forms are also checked in code.
- **Topic ledger:** a summary and key terms per theme, the subject now, and a glossary of names. The note-taker reads it every window, so a subject keeps its words.
- **Every idea carries:** a type (claim, decision, action with owner, question, resource, person), a statement label, the note sentences behind it, and the original Ukrainian text. The viewer shows them when you select the idea, plus a key point per theme.
- **Metrics in every snapshot:** update time, lag (speech to map), prompt and output tokens per model call. The log warns at 80% of a context.

## How it evolved

| Step | Change | Result |
|---|---|---|
| One loop | Foundation Models edits the map every window | A "black hole" topic swallowed the talk; 20 themes, 83 ideas |
| POC (`389e452`) | Two loops; a 12B model places notes | Never stale; 1 found, 8 partly, 1 missing |
| Iteration 2 (`bed5cfe`) | Topic ledger, original text, glossary, continuity | Notes kept their subject; ledger rewrite slowed updates to 290 s; 1 / 6 / 3 |
| Iteration 3 (`399f9be`) | Typed ideas, statement labels, incremental ledger, details panel | **3 / 5 / 2**, best score; updates steady at ~130 s |
| Content fixes (`1ea6bf5`) | Notes must carry content; original words per idea; prompt metric | "Only discussed" notes 31% → 19%; a person rule made themes of names (2 / 3 / 5), fixed with one people theme |
| Live (`09eb980`) | Microphone, follow mode, `live.sh` | Worked on a played recording; a user's own test stalled and lost audio |
| Live fixes (`8f64dbe`) | Recorder thread, output caps, map before ledger, ASR on CPU | No stall, no lost audio; lag 86–179 s, updates 29–45 s |

Score = minute overlap per theme of a reference map made from the full transcript: found ≥ 0.4, partly 0.2–0.4. The reference and the test recording are private and not in the repo.

## What we learned

### About the models

1. **A model that rewrites a growing structure ends up copying it.** gemma4:12b stopped adding anything after ~50 ideas. Ask for small decisions, such as placements by number, and apply them in code.
2. **Concrete examples in prompts leak into the output.** It happened three times. Describe the shape you want instead of showing an instance.
3. **Yes/no fields get gamed.** A `skip` flag was set to true for every note. Encode the choice in a value the model must fill meaningfully, like theme `-`.
4. **Fix the count in the schema.** minItems = maxItems = the number of notes, plus one follow-up call for missing ones, filed 95%+ of notes.
5. **Rules about people are read as structure.** "One idea per person" produced themes named after people. Enforce placement rules in code, not in prose.
6. **A small on-device model (~3B) can't pull substance from noisy Ukrainian speech.** It writes "the team discussed X" instead of what was said. A 12B model reading the original text does much better. Keeping the original words with each idea is the safety net.
7. **Rewriting state every round drifts and slows down.** A full ledger rewrite went from 72 to 290 s, and its summaries drifted to the latest notes. Extend only what an update touched.
8. **Names need a source of truth.** The glossary mapped a misheard word to the wrong product and a first name to a company. Code now keeps only forms that occur in the transcript and never remaps a form. Consistent mishearings can only be fixed by a seeded list.

### About live on a 16 GB Mac

1. **Foundation Models fails when memory is short.** Its safety check can't load (`SensitiveContentAnalysisML` error 15, wrapping `ModelManagerError 1013`), so every call fails. Live, next to Parakeet and gemma4:12b, that's every call. Offline it showed up as unexplained 5-minute gaps.
2. **The GPU doesn't share well.** Parakeet takes 1.6 s per window on an idle GPU and 42–83 s while gemma4:12b generates. On the CPU it takes 21–28 s under the same load, but that grows towards 50 s over a long run.
3. **A recorder must never wait for the recognizer.** Reading the microphone between transcriptions dropped about half of a 20-minute meeting.
4. **Cap every model call.** A structured-output call once repeated itself for 5 minutes (13,000 tokens) and stalled the map. Use the same context size for every caller of a shared Ollama model, or it reloads.
5. **Work that only the next round needs goes after publishing.** Moving the ledger update after the snapshot cut visible update time from ~110 s to ~35 s.
6. **Prompt sizes stayed safe:** at most 4.7k of 8k tokens for the map model and 1.7k of 4k for the note-taker. Watch them anyway: Ollama cuts long prompts silently.

### About the process

- **The user's own live test found what simulations missed:** dropped audio, GPU contention, a runaway call. Replays from a prepared transcript hid all three, because speech recognition wasn't running. Test live, at full length, early.
- **Measure before guessing.** Every real cause (memory, GPU contention, runaway generation, the missing fallback model) came from a logged number or an error that used to be swallowed. Log the underlying error, not the wrapper.
- **One fixed reference map plus a simple score** made iterations comparable. Reading the map caught what the score missed: empty labels, names turned into themes.

## Open problems, most important first

1. **Lag of 1.5–3 minutes.** Each update waits for 4 windows, then 4 note calls, then placement.
2. **Speech recognition under load.** On the CPU it degrades over a long run; on the GPU it's unusable next to the map model.
3. **Sparse or empty notes** from gemma4:12b live (0–1 per window), and one lost window when a call hit the cap.
4. **Type calibration:** descriptions get typed as decisions, introductions as claims.
5. **Themes freeze early and merges get vague,** which keeps the score at about 3 of 10 themes found.
6. **No speakers live:** pyannote needs the whole file.
7. **Names that speech recognition gets wrong the same way every time** stay wrong without a seeded glossary.

## Recommendations for the next iterations

1. **Drop the separate note step in live mode.** The map model already reads the Ukrainian text; let it write typed ideas straight from the transcript in one call per batch. That removes about two thirds of the model work, frees the machine for speech recognition, and allows updates every ~2 windows. Expected: lag under a minute. Keep Foundation Models notes for machines with more memory.
2. **Speech recognition on the Neural Engine** in the native app (Core ML Parakeet, e.g. FluidAudio). The Neural Engine is separate from the GPU, so there's no competition with the map model. Verify that the Ukrainian model really loads: FluidAudio silently falls back to stock Parakeet.
3. **A live evaluation harness:** a script that plays the reference recording through `live.sh` and reports score, lag percentiles, notes per window, lost windows and prompt sizes. Every change gets one number set.
4. **Calibrate types** with code checks: an action needs an owner and a future verb, and a person comes from an introduction.
5. **Re-derive themes every ~15 minutes** from all idea labels (small output: names plus idea numbers), and split full themes instead of merging.
6. **Seed the glossary** from the user before a meeting: participants' tools, companies and products.
7. **Streaming speaker labels** as separate work; speaker chips on ideas then come cheap.
8. **For the native app:** the viewer's model (themes → typed ideas → notes and original words, key point per theme) is the data model to keep. The snapshot JSON is a workable contract between the engine and the UI.

## How to pick it up

```bash
git switch feat/live-mindmap-poc
ollama pull gemma4:12b
NOTES_MODEL=gemma4:12b experiments/mindmap/live.sh            # microphone
NOTES_MODEL=gemma4:12b LIMIT=12 experiments/mindmap/live.sh rec.m4a   # repeatable test
```

The branch is local only and has not been pushed (public repo; audit before pushing).
