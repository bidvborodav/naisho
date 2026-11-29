# Naisho for Mac: plan

Status: design only, no code yet (2026-11-29).

## Goal

The same transcript the CLI makes, without opening a terminal: drop a recording, choose the language and the number of speakers, read the transcript. The app is small: it downloads a language's model only when someone asks for it. After that it works fully offline, and recordings never leave the Mac.

## Not in v1 (YAGNI)

- Editing transcripts, renaming speakers, playback synced to text
- A queue of several files, a menu bar extra, live microphone input
- Whisper-family models (needed only for languages Parakeet does not cover)
- A catalog fetched from the internet: the catalog ships with the app, and new languages arrive with app updates
- App Store distribution
- Older macOS versions: **macOS 27 only**

## Engine: native Core ML, through FluidAudio

Both stages have Core ML builds, so the app is pure Swift with no Python.

| Stage | CLI today (PyTorch, MPS) | App (Core ML, FluidAudio) |
|---|---|---|
| Speakers (any language) | pyannote `speaker-diarization-community-1` | `FluidInference/speaker-diarization-coreml`: Core ML conversions of community-1, not retrained. Only the community-1 files are downloaded (129 MB in all). Reported within ~1% DER of PyTorch |
| Speech to text | `parakeet-tdt-0.6b-v3-uk`, Transformers | The same fine-tune's own Core ML int8 build, `coreml/int8/parakeet-tdt-0.6b-v3/` only (about 0.6 GB of the 4.85 GB repo), on the Neural Engine. The model card reports ~190x real time on an M3 Pro |
| Audio | ffmpeg, mono 16 kHz, `highpass=f=80` | AVFoundation to mono 16 kHz, then an 80 Hz high-pass biquad (Accelerate) |

**Fallback, only if the spike fails:** a Python engine that runs `naisho --events` and reads JSON progress lines. Not designed further until needed.

## Models on demand

### Catalog

`Catalog.json` ships inside the app. It holds two lists.

- **Models**: `id`, `kind` (`speakers` or `speech`), `family` (`pyannote-coreml`, `parakeet-tdt`), Hugging Face `repo`, a pinned `revision` (commit hash), and the exact `files` with size and SHA-256. It also holds `licence` and `credit`.
- **Languages**: `code`, `name` in that language and in English, and the `speech` model that handles it.

```json
{
  "languages": [
    { "code": "uk", "name": "Українська", "english": "Ukrainian", "speech": "parakeet-uk-int8" }
  ],
  "models": [
    { "id": "parakeet-uk-int8", "kind": "speech", "family": "parakeet-tdt",
      "repo": "ihnatov-yuri/parakeet-tdt-0.6b-v3-uk", "revision": "<commit>",
      "files": [{ "path": "coreml/int8/parakeet-tdt-0.6b-v3/…", "bytes": 0, "sha256": "…" }],
      "licence": "CC BY 4.0",
      "credit": "Yuri Ihnatov (https://ihnatov.nl), fine-tuned from NVIDIA Parakeet TDT 0.6B v3 (CC BY 4.0)" }
  ]
}
```

**Adding a language** means one catalog entry, tested on real audio first:
- the language;
- its speech model, if it is new. It is new only when it is a model family the app does not run yet, such as Whisper.

The speaker model is shared by every language.

**Each language gets a model that is right for it, never auto-detection across languages.** This keeps the CLI rule: Ukrainian always uses the Ukrainian fine-tune, because stock Parakeet cannot tell Ukrainian from Russian. A language is offered only when it has a model in the catalog that was checked on it.

Likely next languages: the 25 European languages of stock Parakeet v3 (`FluidInference/parakeet-tdt-0.6b-v3-coreml`), once its licence is clear. Its card says both CC BY 4.0 and Apache 2.0. Each language is added only after a check on real audio, because stock v3 picks the language itself.

### Download

- **Source:** `https://huggingface.co/{repo}/resolve/{revision}/{path}`, for the listed files only. No account or token: the three repos show no gate (to confirm in step 2).
- **Process:** `URLSession` download tasks with progress, a free-space check first, and resume after a dropped connection. Each file is checked against its SHA-256, and the folder is moved into place only when every file matches. A half-finished download is never used.
- **Storage:** `~/Library/Application Support/Naisho/Models/{id}/{revision}/`. Files are pinned by revision and hash, so the model that runs is exactly the one that was tested. This also guards against FluidAudio falling back to stock Parakeet: the app passes it a verified local folder and never lets it download on its own.
- **Updates:** a newer model is a new catalog entry in an app update. The old folder is deleted only after the new one is verified.

### Privacy

- The only network use is a download the person started, to `huggingface.co`.
- No recordings, transcripts, accounts or telemetry leave the Mac. Hugging Face sees only the IP address and which files were requested.
- The sandbox gets `com.apple.security.network.client` for downloads only. Transcribing never touches the network.
- Wording in the app: "Naisho goes online only to download a language you choose. Your recordings never leave this Mac."

## Licences

| Part | Licence | What we do |
|---|---|---|
| Speaker model (FluidInference conversion of pyannote community-1) | CC BY 4.0 (scope in its NOTICE.md) | Show the credit and licence link |
| Parakeet UK | CC BY 4.0 | Show the author's requested credit and licence link; we don't change the model |
| FluidAudio | Apache 2.0 | Include its licence and NOTICE in the app |

People download the models from Hugging Face themselves, so the app does not redistribute them. It still shows each model's credit in Settings → Languages and in Acknowledgements.

## Architecture

```
mac/
  NaishoKit/              Swift package, no UI, `swift test`
    Catalog.swift         decode Catalog.json; which languages are installed
    ModelStore.swift      download, resume, verify SHA-256, install, delete
    Segment.swift         port of segment.py: merge, drop, split at low energy, gaps
    Render.swift          port of render.py: txt, srt, json
    Audio.swift           decode + high-pass + rms + energy cut
    SpeechModel.swift     protocol; ParakeetModel is the only one for now
    Pipeline.swift        diarize -> segment -> fill gaps -> transcribe; AsyncThrowingStream<Event>
    Job.swift             @Observable state for the UI: stage, fraction, time left, result
  naisho-mac/             tiny command-line target, used by the spike to compare with the Python CLI
  Naisho/                 SwiftUI app (Xcode project), macOS 27, Swift 6
```

- `SpeechModel` has one conformer, `ParakeetModel`. A new family, such as Whisper through WhisperKit, adds one conformer, chosen by the catalog's `family`.
- `Segment` and `Render` are pure and get the same test cases as `tests/test_segment.py` and the render tests, so both versions agree.
- `ModelStore` is tested with a stubbed `URLProtocol`: a good download, a wrong hash, a resumed download, cancelling, and a full disk.
- Stages run one after the other and each model is freed before the next loads (16 GB RAM).
- Brand strings and the accent color come from one place, as `brand.py` does for the CLI.

## Interface (Apple HIG)

One window, three states. Plain language and no jargon: "speakers", not "diarization".

1. **Ready**: a large drop area, "Drop a recording here", with an Open… button (⌘O). Below it, **Language** and **Speakers** (Automatic, 1–10).
   - If the chosen language isn't downloaded yet, a line under the pickers says "Ukrainian needs a one-time download of 700 MB.", with a **Download** button.
   - While it downloads, the line shows progress and Cancel, and the drop area stays usable.
   - The first launch preselects the Mac's language if it is in the catalog, otherwise Ukrainian.
2. **Working**: the file name, the three stages from the CLI (Preparing audio, Finding speakers, Transcribing) with check marks, one progress bar, "About 1 min left", and Cancel (⌘.). The Dock icon shows progress. A notification arrives when it finishes if the window is in the background.
3. **Done**: the transcript in a read-only text view, each speaker in its own color, with timestamps. Toolbar: Show in Finder, Copy, Transcribe Another. The files are written next to the recording, as the CLI does.

**Settings (⌘,)**:
- **General**: output formats (.txt always, .srt, .json).
- **Languages**: each language with its size and a status (Downloaded, Download, or Update), Delete, and the model credit. The shared speaker model is listed once, as "Speaker detection, used by all languages".

**Errors** say what happened and what to do:
- "Naisho couldn't read this file. Try converting it to .m4a or .wav."
- "The download stopped. Check your connection and try again. It picks up where it left off."
- "Not enough space. Ukrainian needs 700 MB free."

**Accessibility**:
- every control has a VoiceOver label;
- progress and download completion are announced;
- the full keyboard path works (open, start, cancel, copy);
- colors are not the only speaker cue (the text says "Speaker 1");
- Reduce Motion turns off animation;
- light and dark mode.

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

The window footer says "Stays on this Mac", as the CLI panel does: true of every recording, since only model downloads go online. The app reads only the file it was given and writes next to it (security-scoped access through the open panel or drop).

## Steps

Each step is a branch, tested before it is merged.

1. **`spike/coreml`**: `NaishoKit` ports of `segment.py`, `render.py` and the audio steps, plus `naisho-mac in.m4a --speakers N`, reading models from a local folder. Run it on the files used in `docs/validation.md`. Check:
   - the fine-tune is the one running (`config.json`, and Ukrainian text unlike the stock model's);
   - speaker turns against pyannote PyTorch, and text disagreement against the Python transcript, scored with one global alignment as in `docs/accuracy.md`;
   - speed and peak memory against `docs/speed.md`.

   Write `docs/coreml-spike.md`. If it matches, go on. If not, decide between fixing it and the Python fallback.
2. **`feat/mac-models`**: `Catalog`, `ModelStore` and the Ukrainian catalog entry with pinned revisions and hashes. Tests with a stubbed network. One real download without an account confirms the repos are not gated.
3. **`feat/mac-kit`**: `Pipeline` events, `Job`, cancelling, errors. Tests with a stand-in pipeline for time left, cancelling and a failed run.
4. **`feat/mac-app`**: the three window states, the download line, Settings (General, Languages), errors, accessibility, Acknowledgements. Check on a real recording that the app's `.txt` matches `naisho-mac`'s byte for byte.
5. **`feat/mac-package`**: sign and notarize, Developer ID distribution. No models in the bundle.
6. **Later, one branch per language**: a catalog entry, after a check on real audio in that language.

## Open questions

- The FluidAudio diarizer: does it take `num_speakers` and give exclusive (non-overlapping) turns like `exclusive_speaker_diarization`? If not, the turns need flattening in `Segment`.
- Stock Parakeet v3 Core ML: CC BY 4.0 or Apache 2.0? This decides when other languages can be added.
- AVFoundation decoding vs ffmpeg: do they give the same samples closely enough that the transcripts match? The spike answers this.
