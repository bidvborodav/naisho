# Naisho for Mac: plan

Status: design only, no code yet (2026-11-29).

## Goal

The same transcript the CLI makes, without opening a terminal: drop a recording, pick the number of speakers, read the transcript. It stays fully offline and private, and the models ship inside the app.

## Not in v1 (YAGNI)

- Editing transcripts, renaming speakers, playback synced to text
- A queue of several files, a menu bar extra, live microphone input
- Whisper fallback, languages other than Ukrainian
- App Store distribution
- Older macOS versions: **macOS 27 only**

## Engine: native Core ML, through FluidAudio

Both models already exist as Core ML builds, so the app can be pure Swift with no bundled Python.

| Stage | CLI today (PyTorch, MPS) | App (Core ML, FluidAudio) |
|---|---|---|
| Speakers | pyannote `speaker-diarization-community-1` | FluidAudio offline diarizer, a Core ML conversion of community-1 (fbank, segmentation, embeddings, PLDA). Reported within ~1% DER of PyTorch |
| Speech to text | `parakeet-tdt-0.6b-v3-uk`, Transformers | The same fine-tune's own Core ML int8 build (`coreml/int8/parakeet-tdt-0.6b-v3/`, 567 MB encoder, Neural Engine). The model card reports ~190x real time on an M3 Pro |
| Audio | ffmpeg, mono 16 kHz, `highpass=f=80` | AVFoundation to mono 16 kHz, then an 80 Hz high-pass biquad (Accelerate) |

The Parakeet UK repo already ships the Core ML build in FluidAudio's layout (folder name `parakeet-tdt-0.6b-v3`, `config.json` names it `uk_v5`). No conversion is needed.

**Known risk:** FluidAudio silently falls back to stock Parakeet v3 if the custom folder fails to load. The app loads only from a local folder, never downloads, and checks `config.json` names `ihnatov-yuri/parakeet-tdt-0.6b-v3-uk` before it starts.

**Fallback, only if the spike fails:** a Python engine that runs `naisho --events` and reads JSON progress lines. Not designed further until needed.

## Licences (models ship inside the app)

| Part | Licence | What we must do |
|---|---|---|
| pyannote community-1 (and FluidAudio's conversion) | CC BY 4.0 | Credit pyannote, link the licence, say it was converted to Core ML |
| Parakeet UK | CC BY 4.0 | Credit "Yuri Ihnatov (https://ihnatov.nl), fine-tuned from NVIDIA Parakeet TDT 0.6B v3 (CC BY 4.0)", link the licence, say whether we changed it (we don't) |
| FluidAudio | Apache 2.0 | Include its licence and NOTICE |

All of it goes into an Acknowledgements file shown from the About window. community-1 is gated on Hugging Face for contact details, but CC BY 4.0 allows redistribution. Check FluidAudio's diarizer model card for its own terms before step 4.

## Architecture

```
mac/
  NaishoKit/              Swift package, no UI, `swift test`
    Segment.swift         port of segment.py: merge, drop, split at low energy, gaps
    Render.swift          port of render.py: txt, srt, json
    Audio.swift           decode + high-pass + rms + energy cut
    Pipeline.swift        diarize -> segment -> fill gaps -> transcribe; AsyncThrowingStream<Event>
    Job.swift             @Observable state for the UI: stage, fraction, time left, result
  naisho-mac/             tiny command-line target, used by the spike to compare with the Python CLI
  Naisho/                 SwiftUI app (Xcode project), macOS 27, Swift 6
```

- `Segment` and `Render` are pure and get the same test cases as `tests/test_segment.py` and the render tests, so both versions agree.
- `Pipeline` reports progress as events, and the UI is just one way of showing them, as `on_progress` already works in the CLI.
- Brand strings and the accent color come from one place, as `brand.py` does for the CLI.
- Stages run one after the other and each model is freed before the next loads (16 GB RAM).

## Interface (Apple HIG)

One window, three states. Plain language and no jargon: "speakers", not "diarization".

1. **Ready**: a large drop area, "Drop a recording here", with an Open… button (⌘O). Below it: **Speakers** (Automatic, 1–10). Output formats (.txt always, .srt, .json) live in Settings (⌘,), because people set them once. `--fast` is left out: the Core ML diarizer's speed is measured first.
2. **Working**: the file name, the three stages from the CLI (Preparing audio, Finding speakers, Transcribing) with check marks, one progress bar, "About 1 min left", and Cancel (⌘.). The Dock icon shows progress. A notification arrives when it finishes if the window is in the background.
3. **Done**: the transcript in a read-only text view, each speaker in its own color, with timestamps. Toolbar: Show in Finder, Copy, Transcribe Another. The files are written next to the recording, as the CLI does.

Errors say what happened and what to do, for example "Naisho couldn't read this file. Try converting it to .m4a or .wav."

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
- macOS 27 only, so use current SwiftUI APIs directly, with no availability checks.

The window says "Stays on this Mac" in the footer, as the CLI panel does. The app makes no network requests and runs in the App Sandbox without the network permission. It may read only the file it was given and write next to it (security-scoped access through the open panel or drop).

## Steps

Each step is a branch, tested before it is merged.

1. **`spike/coreml`**: `NaishoKit` ports of `segment.py`, `render.py` and the audio steps, plus `naisho-mac in.m4a --speakers N`. Run it on the files used in `docs/validation.md`. Check:
   - the fine-tune is the one running (`config.json`, and Ukrainian text unlike the stock model's);
   - speaker turns against pyannote PyTorch, and text disagreement against the Python transcript, scored with one global alignment as in `docs/accuracy.md`;
   - speed and peak memory against `docs/speed.md`.

   Write `docs/coreml-spike.md`. If it matches, go on. If not, decide between fixing it and the Python fallback.
2. **`feat/mac-kit`**: `Pipeline` events, `Job`, cancelling, errors. Tests with a stand-in pipeline for time left, cancelling and a failed run.
3. **`feat/mac-app`**: the three window states, Settings, errors, accessibility, Acknowledgements. Check on a real recording that the app's `.txt` matches `naisho-mac`'s byte for byte.
4. **`feat/mac-package`**: models in the app bundle (int8 Parakeet ~0.6 GB plus the diarizer), sign and notarize, Developer ID distribution.

## Open questions

- The FluidAudio diarizer: does it take `num_speakers` and give exclusive (non-overlapping) turns like `exclusive_speaker_diarization`? If not, the turns need flattening in `Segment`.
- Is FluidAudio's own model card for the diarizer CC BY 4.0, matching community-1?
- AVFoundation decoding vs ffmpeg: do they give the same samples closely enough that the transcripts match? The spike answers this.
