# Naisho for Mac: plan

Status: design only, no code yet (2026-11-29).

## Goal

The same transcript the CLI makes, without opening a terminal: drop a recording, pick the number of speakers, read the transcript. It stays fully offline and private.

## Not in v1 (YAGNI)

- Editing transcripts, renaming speakers, playback synced to text
- A queue of several files, a menu bar extra, live microphone input
- Whisper fallback, languages other than Ukrainian
- App Store distribution

## The one decision that shapes everything: which engine runs the models

| | A. Python engine (today's pipeline) | B. Native Core ML (FluidAudio) |
|---|---|---|
| Accuracy | Already measured (`docs/accuracy.md`) | Unknown: needs the same checks again |
| Speed | 8.5x real time (`docs/speed.md`) | Unknown, possibly faster on the Neural Engine |
| Memory | Up to 6 GB peak | Likely less |
| App size | Python, torch and models: about 2–3 GB | Swift and Core ML models only |
| Shipping to others | Hard: bundle Python, sign every binary | Normal Mac app |
| Risk | Low | FluidAudio silently falls back to stock Parakeet v3; the diarizer is a different model than community-1 |

**Recommendation: build the app against an `Engine` protocol, starting with A, and spike B on the side.**
- A gives a working app at once on this Mac, with the validated pipeline.
- The spike decides with numbers whether B replaces A. If B matches on accuracy, it removes the Python bundling problem altogether.
- The UI does not change either way.

## Architecture

```
mac/
  NaishoKit/            Swift package, no UI, unit-tested with `swift test`
    Engine.swift        protocol: run(file, options) -> AsyncThrowingStream<Event>
    Event.swift         stage(i), fraction(0..1), estimate(audioSeconds), done(paths), failed(message)
    PythonEngine.swift  starts `naisho --events`, reads JSON lines from stdout
    Job.swift           @Observable state the UI shows: stage, fraction, time left, result
  Naisho/               SwiftUI app target (Xcode project)
```

- Swift 6, SwiftUI, Observation, macOS 15 or later, Apple silicon only.
- `Job` holds all the logic the views need (time left, stage titles), so views stay thin and `Job` is tested with a fake engine.
- Brand strings and the accent color come from one place, as `brand.py` does for the CLI.

### Python side: one small change

Add `--events` to the CLI: instead of the rich panel it prints one JSON object per line to stdout. For example:

```json
{"stage": 1}
{"fraction": 0.42}
{"audio_seconds": 1564.2}
{"done": {"txt": "/path/in.txt"}}
{"error": "ffmpeg could not read the file"}
```

`EventView` gets the same methods as `StatusView` (`stage`, `set_fraction`, `details`, `finish_stage`), so `cli.py` only chooses between the two. The model code does not change. Cancelling is the app ending the process: there is no stage cache, so nothing is left half-written except the temporary WAV, which the system cleans up.

## Interface (Apple HIG)

One window, three states. Plain language and no jargon: "speakers", not "diarization".

1. **Ready**: a large drop area, "Drop a recording here", with an Open… button (⌘O). Below it: **Speakers** (Automatic, 1–10) and a **Faster speaker detection** toggle with the note "Speaker labels may differ". Output formats (.txt always, .srt, .json) live in Settings (⌘,), because people set them once.
2. **Working**: the file name, the three stages from the CLI (Preparing audio, Finding speakers, Transcribing) with check marks, one progress bar, "About 4 min left", and Cancel (⌘.). The Dock icon shows progress. A notification arrives when it finishes if the window is in the background.
3. **Done**: the transcript in a read-only text view, each speaker in its own color, with timestamps. Toolbar: Show in Finder, Copy, Transcribe Another. The files are written next to the recording, as the CLI does.

Errors say what happened and what to do, for example "Naisho couldn't read this file. Try converting it to .m4a or .wav." Missing models get their own screen with the setup steps.

Accessibility: every control has a VoiceOver label; progress is announced on each stage change; the full keyboard path works (open, start, cancel, copy); colors are not the only speaker cue (the text says "Speaker 1"); Reduce Motion turns off animation; light and dark mode.

### macOS 27 design (Liquid Glass)

Sources: Apple's HIG change log (2025–2026) and reports on the macOS 27 revisions. The HIG pages themselves were not readable by tool, so recheck this list in a browser before step 3.

- **Standard components only.** Toolbars, sheets, buttons, menus and search pick up Liquid Glass when built with the current Xcode. No custom `.glassEffect()` in v1.
- **Glass belongs to controls, not content.** The drop area and the transcript stay plain, readable surfaces. Glass is only for the toolbar layer.
- **Don't fake translucency.** macOS 27 lets people choose how clear or tinted glass is, and Reduce Transparency makes it opaque. Use system materials and colors only, and test both settings plus Increase Contrast.
- **Unified toolbar**, macOS 27 style: a title and a few buttons. Let the transcript scroll under it with the system scroll edge effect (HIG, June 2026).
- **Menu icons sparingly** (HIG menu guidance, June 2026): the standard menus, plus Open…, Copy Transcript and Show in Finder.
- **Touch on Mac** (HIG, October 2026): no control appears only on hover, and controls use standard sizes.
- **App icon**: a layered Liquid Glass icon made in Icon Composer 2. Symbols come from SF Symbols 8.
- Design against Apple's macOS 27 UI kit (Figma or Sketch).

The window says "Stays on this Mac" in the footer, as the CLI panel does. The app makes no network requests; turn on App Sandbox without the network permission once the engine allows it (B, or A with a bundled Python).

## Steps

Each step is a branch, tested before it is merged.

1. **`feat/events`** (Python): `--events` and `EventView`, with unit tests. The panel output does not change.
2. **`feat/mac-kit`**: `NaishoKit` with `Engine`, `Event`, `Job`, `PythonEngine`. Tests: decoding events, time left, cancelling, a failed run, all with a fake engine. `PythonEngine` points at the local `.venv` for now.
3. **`feat/mac-app`**: the three window states, Settings, errors, accessibility. Check on a real recording that the app's `.txt` matches the CLI's byte for byte.
4. **`spike/coreml`** (any time after step 2): FluidAudio diarizer plus a Core ML build of `parakeet-tdt-0.6b-v3-uk` on the files used in `docs/validation.md`. Check that the fine-tune actually loaded (Ukrainian text, not the stock model's output). Measure speed, memory and disagreement as in `docs/accuracy.md`. Write `docs/coreml-spike.md`. If it matches, add `CoreMLEngine` and make it the default.
5. **`feat/mac-package`**: depends on step 4. With B: sign and notarize an ordinary app, models in `~/Library/Application Support/Naisho/models`. With A: bundle a standalone Python with `uv`, then the same.

## Open questions

- Model licenses: may community-1 and the Parakeet UK fine-tune be shipped inside the app, or must people download them once themselves? This decides the first-run screen.
- Is a Core ML build of the Parakeet UK fine-tune available, or must it be converted? Conversion would add work to step 4.
- Is macOS 15 the right minimum, or only the current macOS?
