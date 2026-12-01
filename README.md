# Naisho (ないしょ)

<p align="center">
  <img src="docs/poster.png" width="560"
       alt="Naisho poster: Your recordings stay on your Mac. Offline Ukrainian transcripts that show who said what.">
</p>

Naisho turns an audio recording into a timestamped Ukrainian transcript that shows who said what. It runs entirely on your Mac, so your recordings stay on it.

```sh
naisho memo.m4a --speakers 2
```

```
╭─ ないしょ ── New Recording 65.m4a · 88:47 audio · about 10 min.  ─╮
│ ✔ Preparing audio     ━━━━━━━━━━━━━━━━━━  100%  0:11            │
│ ✔ Finding speakers    ━━━━━━━━━━━━━━━━━━  100%  5:20            │
│ ✔ Transcribing        ━━━━━━━━━━━━━━━━━━  100%  3:05            │
╰───────────────────────────────────────────── stays on this Mac ─╯
```

## Install

You need a Mac with [Homebrew](https://brew.sh) and a free [Hugging Face](https://huggingface.co) account. Naisho is tested on an M1 Pro with 16 GB of memory. The models take about 2.5 GB of disk space, and the Python packages about 1.3 GB.

Run all commands from the Naisho project folder.

### 1. Install uv and ffmpeg

```sh
brew install uv ffmpeg
```

### 2. Download the models

First, accept the terms on the [speaker detection model page](https://huggingface.co/pyannote/speaker-diarization-community-1). Then sign in and download both models. To sign in, use your browser or an [access token](https://huggingface.co/settings/tokens).

```sh
uvx --from huggingface_hub hf auth login
uvx --from huggingface_hub hf download pyannote/speaker-diarization-community-1 --local-dir models/community-1
uvx --from huggingface_hub hf download ihnatov-yuri/parakeet-tdt-0.6b-v3-uk --local-dir models/parakeet-uk --exclude "coreml/*"
```

### 3. Install Naisho

Choose one option. Both keep Naisho's Python packages separate from the rest of your Mac.

#### Option A: Command on your Mac

Use this to run `naisho` from any folder.

```sh
uv tool install --python 3.12 --editable .
```

If your terminal can't find `naisho`, run `uv tool update-shell`, then open a new terminal window.

To uninstall, run `uv tool uninstall naisho`.

#### Option B: Virtual environment

Use this to keep everything inside the project folder, for example when you work on the code.

```sh
uv venv --python 3.12 .venv
source .venv/bin/activate
uv pip install -e .
```

In each new terminal window, run `source .venv/bin/activate` from the project folder before you use `naisho`.

To uninstall, delete the `.venv` folder.

> [!IMPORTANT]
> Keep the project folder after you install. Both options run Naisho from it and read the models in `models/`. If you move the models, set `NAISHO_MODELS` to their new location.

## How it works

1. Prepares the audio with ffmpeg.
2. Finds speakers, using pyannote.
3. Transcribes each speaker's turn in Ukrainian, using Parakeet.
4. Saves the transcript next to the recording.

While Naisho runs, a status panel shows the recording length, the estimated time and the progress.

## Options

| Option | Effect |
|---|---|
| `--speakers N` | Sets the number of speakers. Use it when you know how many people speak. |
| `--fast` | Makes speaker detection about 2x faster. Some speech may be assigned to a different speaker than in default mode.[^fast] |
| `--srt` | Also saves an .srt subtitle file. |
| `--json` | Also saves the transcript as JSON. |

[^fast]: In testing, `--fast` assigned 4.3% of a 5-minute, 2-speaker clip differently from default mode. On a 64-minute recording with the speaker count detected automatically, it assigned 19.2% of speech differently and found 9 speakers instead of 11.

## Performance

On an M1 Pro, a 64-minute recording takes about 7.5 minutes at default settings.
<!-- TODO: re-run this benchmark on the current version before publishing. -->

## Privacy

Naisho needs the internet only during setup, to download the models. After that, it works offline. Usage reporting is off.

## Limits

- Naisho works with Ukrainian only.
- Results are weaker with overlapping speech, surzhyk (mixed Ukrainian and Russian), strong dialects, or distant, noisy audio.
- Neither word accuracy nor speaker assignment has been checked against a hand-made transcript, so review important passages.
