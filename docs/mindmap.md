# Live mind map: proof of concept

Question: can Naisho build a mind map **while** a conversation happens, updated every 30–60 s, fully on device (M1 Pro, 16 GB)?

The POC is finished: lessons and recommendations for the next iterations are in `docs/mindmap-retrospective.md`.

Answer so far: **yes for the mechanics, not yet for the quality.** A live, local, never-stale map works end to end. Its themes are still well below a map made from the full transcript.

Code: `experiments/mindmap/`. Test input: a 64-minute, multi-speaker Ukrainian meetup recording (84 windows of ~45 s). Nothing from the recording is committed.

## Pipeline

```
audio ─► feed.py ─────────► notes.swift ──────────► replan.py ──────────► viewer.html
         Parakeet, 45 s      Foundation Models       gemma4:12b (Ollama)    map + topic ribbon
         ~2 s per window     English notes, ~3 s     every ~4.5 min, ~45 s
```

**Live** (needs Ollama with gemma4:12b and qwen3.5:4b, and the repo's `.venv`):

```bash
experiments/mindmap/live.sh            # default microphone; Ctrl-C ends the meeting
experiments/mindmap/live.sh 1          # another input (ffmpeg -f avfoundation -list_devices true -i "")
experiments/mindmap/live.sh rec.m4a    # a recording played in real time (demo, test); LIMIT=12 for 12 minutes
```

It records with ffmpeg, transcribes each ~45 s window (cut at the quietest moment), takes notes and updates the map every 4 windows, and opens the viewer, which follows the map as it grows. Everything goes to `~/naisho-live/<date_time>/`: the transcript windows, notes, ledger, map snapshots and logs. Audio is never saved. After Ctrl-C the last words are transcribed and the map gets a final update. Settings are environment variables listed at the top of the script.

**Pieces** (for tests):

```bash
python experiments/mindmap/feed.py in.m4a --realtime > feed.jsonl   # or: feed.py --mic
python experiments/mindmap/replan.py feed.jsonl --follow --notes-bin ./notes --fallback qwen3.5:4b > snapshots.jsonl
python experiments/mindmap/replan.py notes.jsonl > snapshots.jsonl  # replay a notes log
# open viewer.html and pick snapshots.jsonl, or serve the folder: viewer.html?src=snapshots.jsonl
```

Metrics in every snapshot and log line: update time, **lag** (seconds from a window's text to the map that includes it), and **prompt size** per model call (`calls`, prompt and output tokens) plus the note-taker's largest prompt against its 4,096-token context. The log warns at 80% of either context: Ollama cuts longer prompts without an error.

## Design: two loops

1. **Fast loop: notes, every window.**
   - Foundation Models writes 1–3 short English notes per window, with label, one sentence and minute. English is its strongest language; Ukrainian is not officially supported.
   - It never touches the map, so it cannot mess it up.
   - A refusal by its guardrail (technical talk like "injection") or a failure goes to a fallback Ollama model.
2. **Slow loop: the map, every ~6 windows.**
   - A larger local model sees the whole current map plus the new notes and **places** each note: which theme, which existing idea (by number) or a new one, or `-` for small talk. Code applies the placements.
   - The answer stays small however big the map grows, and every note is accounted for.
   - Seeing the whole map is what files a return to an earlier subject under the right theme.
   - Limits: 10 themes, 8 ideas per theme. Past them, one small call merges ideas (or themes); the model returns groups of numbers and code checks them.

The viewer draws the map as root → themes → ideas with their minutes, plus a ribbon of themes × minutes that shows how the talk came back to subjects.

## Results (64-minute recording)

| | Value |
|---|---|
| Live ASR (Parakeet) | 1.7 s per 45 s window, max 6.4 s |
| Fast loop (Foundation Models) | 3.4 s per window median, p95 4.5 s; 161 notes; no errors; 1 guardrail refusal handled by the fallback |
| Slow loop (gemma4:12b) | 44 s median, max 64 s per update; 159 of 161 notes filed; theme names 100% stable between updates |
| Final map | 7 themes, 45 ideas, 5.2 words per idea |
| Against a reference map made from the full transcript (10 themes) | about 4 themes recovered, 3 partly, 3 missing |

Memory: the 16 GB Mac swapped heavily (6.6 of 8 GB swap) while gemma4:12b (7.9 GB) was loaded with a 16k context, and updates stalled for 5–9 minutes while Ollama unloaded and reloaded the model. Prompts stay under ~2k tokens, so the context is now 8k and `keep_alive` is 30 min.

## What failed on the way

| Attempt | What happened |
|---|---|
| One loop: Foundation Models edits the map every window | Surface words as labels, deep nonsense chains; a "black-hole" topic swallowed most talk. Recall through on-device embeddings (`NLEmbedding`) + a verify call helped, but the map still grew to 20 themes, 83 ideas and 430 details. |
| Ukrainian labels on Foundation Models | Noisy labels with typos; English was clearly better. |
| gemma3:4b only | Sentences as labels, raw transcript as details, one idea "continued" for the whole hour. |
| Slow loop rewrites the whole map | gemma3:4b sorted by time, not meaning. gemma4:12b **copied the old map** once it held ~50 ideas: from minute 32 no new note reached it, and update time grew from 35 to 168 s. |
| Placement with a yes/no `skip` field | The model set `skip: true` for every note while filling in a correct placement. Skipping is now written as theme `-`, and an update that files nothing retries once and otherwise keeps its notes for the next update. |
| Model downloads | Ollama's pull timed out on a broken IPv6 route; fetching the same blobs over IPv4 with SHA-256 checks worked. |

## Iteration 2: topic ledger, original excerpts, glossary, continuity

**What changed:**
- The map loop keeps a ledger: an English summary and key terms per theme, the subject now, and a glossary of names with how they were misheard. The note-taker reads it before every window.
- The map model gets each window's Ukrainian text and a "continues" mark next to its notes.
- The test now runs both loops in turns, because they feed each other.

**Score against the reference** by minute overlap per reference theme (found ≥ 0.4, partly 0.2–0.4):

| | Iteration 1 | Iteration 2 |
|---|---|---|
| Found / partly / missing | 1 / 8 / 1 | 1 / 6 / 3 |
| Notes filed | 159 of 161 | 186 of 192 |
| Update time | 44 s median | 72 s → 290 s, growing |
| Note time (Foundation Models) | 3.4 s | 5.7 s |

**Better:**
- Notes keep a subject's words across windows. A discussion that iteration 1 noted as "updating metrics/data" is now noted as skill updates.
- The "subject now" line tracked the meeting correctly almost all the way through.
- Several subjects now form one theme each, where before they were spread across three.

**Worse:**
- The ledger is rewritten in full every update. It slowed from 72 to 290 s and timed out twice, the same failure the full-map rewrite had.
- Theme summaries describe the latest notes rather than the whole theme, which misleads placement.
- 8 of 10 theme names came out in English, because the notes and summaries the model reads are English.

**Next:**
- Update only the ledger entries of themes touched in that update, extending their summaries instead of replacing them, and only add glossary entries.
- Require Cyrillic in theme names, checked in code.

## Iteration 3: node types, statement labels, incremental ledger

**What changed:**
- Every idea has a type: claim, decision, action (with owner), question, resource or person. The note-taker guesses it; the map model sets it, because it reads the Ukrainian text. In code an idea only takes notes of its own type, and merges stay within one type.
- A new idea's label states what was said and makes sense on its own, instead of naming a topic. Each idea keeps its notes' sentences for the detail panel.
- The ledger call sees only the themes an update added to and extends their summaries; code merges the answer. The glossary only grows, and a misheard form is kept only if it occurs in the transcript, so a form can no longer be moved to a wrong name.
- Theme names without Cyrillic are translated by one small call.
- Viewer: a mark per type, a legend, and a detail panel with each idea's notes. After the run: one Ukrainian key point per theme from the ledger call, and selecting an idea shows its notes, owner and the theme's key point.

**Results:**

| | Iteration 1 | Iteration 2 | Iteration 3 |
|---|---|---|---|
| Found / partly / missing | 1 / 8 / 1 | 1 / 6 / 3 | **3 / 5 / 2** |
| Update time | 44 s median | 72 s → 290 s, 2 timeouts | 130 s median, max 233 s, no timeouts |
| Idea types | none | none | 41 claims, 12 actions, 4 people, 4 resources, 3 decisions, 2 questions |
| Theme names in Ukrainian | — | 2 of 10 | 9 of 10 (the tenth is a product name) |

**Better:**
- Labels read as statements (median 8 words), so a node makes sense on its own. A few are still headings.
- A person is no longer turned into a company: a self-introduction stays a person, with their employer.
- Update time stays flat instead of growing.

**Still wrong:**
- Types are miscalibrated. Self-introductions often become claims, and project descriptions become actions. A catch-all "profiles of participants" idea collects several people.
- The glossary keeps names that speech recognition got wrong in the same way every time (a product name heard as a similar English phrase): they do occur in the transcript, so the check passes. Only a seeded list of known names can fix those.
- Foundation Models failed on every window for 5 minutes, and the Ollama fallback failed too (memory), so those minutes have no notes. The note-taker now retries on device once after 2 s and reports Ollama's own error.

### Content fixes (after review: "it names the topic but not the proposed formats")

- Notes must carry the content (what was proposed, the options, the question itself). A note that only says something was discussed is asked again; near-duplicates are dropped. Such notes fell from 31% to 19% with Foundation Models, and to 0 with gemma4:12b taking notes.
- Each idea keeps the original text of its windows, shown under "Дослівно". Key points must be a conclusion, not a list of subjects.
- A rule "one idea per person" made the map model name four themes after participants (score 2 / 3 / 5). All person ideas now go to one "Учасники" theme, enforced in code.

## Live

Two 12-minute live runs of the recording played in real time through `live.sh` (speech recognition, notes and map at once):

| | Notes by qwen3.5:4b (fallback) | Notes by gemma4:12b |
|---|---|---|
| Lag (text → map), per update | 215, 204, 161, 121 s | 146, 209, 217, 103 s |
| Note time per window | 9.5 s | 14 s |
| Notes; "only discussed" | 28; some | 22; none |
| Errors | 0 | 0 |

- **Foundation Models does not work live on 16 GB.** With Parakeet and gemma4:12b loaded, every call fails inside its safety check (`com.apple.SensitiveContentAnalysisML` error 15 wrapping `ModelManagerError 1013`): the system cannot load its own models. This was also the cause of earlier 5-minute gaps. `--notes-model` (live: `NOTES_MODEL`) takes notes with an Ollama model instead.
- gemma4:12b notes are the better choice: it is already loaded, so no extra memory, and it reads Ukrainian better. The map has a people branch with each person's work, questions written as questions, and concrete statements. Too many descriptions are typed as decisions.
- The map trails speech by 2–3.5 minutes: notes for 4 windows plus placement take about as long as the 4 windows themselves.

## Why quality is still below the reference

1. **Themes freeze early.** The first update (minute 4) picks broad themes, and later notes keep being filed under them. Stability is good, but the themes never become the meeting's real subjects.
2. **Compaction makes catch-all ideas.** Merging to stay under 8 ideas per theme produces vague ideas that span 10+ minutes.
3. **Label noise.** Merged labels sometimes carry old idea numbers.

## Next steps

- **Seed the glossary** with names the user expects (tools, companies), so consistent mishearings are corrected.
- **Calibrate types**: a person per speaker introduction, an action only with a future verb and an owner.
- **Re-derive themes every ~15 minutes** from all idea labels. The model returns theme names plus idea numbers, which is small output, so it cannot copy. Keep a theme name when its ideas stay together, so the map does not jump.
- **Split instead of merge** when a theme is full: two specific themes beat one vague one.
- Strip numbers from labels in code.
- Live speakers: pyannote needs the whole file; a streaming diarizer is separate work.
