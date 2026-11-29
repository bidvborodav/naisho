import argparse
import os
import tempfile
import time
from importlib.metadata import version
from pathlib import Path

# Offline and private; must be set before the model libraries are imported.
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("PYANNOTE_METRICS_ENABLED", "0")
os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")

import soundfile as sf  # noqa: E402

import numpy as np  # noqa: E402

from . import brand  # noqa: E402
from .audio import energy_cut, rms, to_wav  # noqa: E402
from .diarize import diarize  # noqa: E402
from .progress import clock, headline  # noqa: E402
from .render import to_json, to_srt, to_txt  # noqa: E402
from .segment import attach_speaker, find_gaps, split_and_merge  # noqa: E402
from .transcribe import transcribe  # noqa: E402
from .view import StatusView, tilde  # noqa: E402

MODELS = Path(os.environ.get("NAISHO_MODELS", Path(__file__).parent.parent / "models"))


def _load(src: Path) -> tuple[np.ndarray, int]:
    """Decode to 16 kHz mono. The wav only exists until it is in memory."""
    with tempfile.TemporaryDirectory(prefix="naisho-") as tmp:
        wav = Path(tmp) / "audio.wav"
        to_wav(src, wav)
        return sf.read(wav, dtype="float32")


GAP_LEVEL = 0.4  # a gap is speech if its rms is this share of typical speech rms


def _with_gaps(audio, sr, chunks):
    """Add uncovered stretches that are loud enough to be speech."""
    if not chunks:
        return chunks
    typical = [rms(audio, sr, s, e) for s, e, _ in chunks if e - s > 2]
    floor = GAP_LEVEL * float(np.median(typical)) if typical else 0.0
    gaps = [
        g for g in find_gaps(chunks, len(audio) / sr) if rms(audio, sr, *g) >= floor
    ]
    return sorted(chunks + attach_speaker(gaps, chunks))


def _header() -> str:
    return brand.header(version("naisho"))


class _Parser(argparse.ArgumentParser):
    def format_help(self) -> str:
        return f"{_header()}\n\n{super().format_help()}"


def main(argv: list[str] | None = None) -> None:
    ap = _Parser()
    ap.add_argument("--version", action="version", version=_header())
    ap.add_argument("input", type=Path)
    ap.add_argument("--speakers", type=int, help="number of speakers (recommended)")
    ap.add_argument(
        "--fast",
        action="store_true",
        help="2x faster speaker detection; speaker labels may differ",
    )
    ap.add_argument("--srt", action="store_true", help="also write subtitles")
    ap.add_argument("--json", action="store_true", help="also write JSON")
    args = ap.parse_args(argv)

    src: Path = args.input
    started = time.monotonic()
    with StatusView(src.name) as view:
        view.stage(0)
        audio, sr = _load(src)
        view.details = headline(len(audio) / sr, args.fast)

        view.stage(1)
        turns = diarize(
            audio,
            sr,
            MODELS / "community-1",
            args.speakers,
            args.fast,
            view.set_fraction,
        )
        chunks = _with_gaps(
            audio, sr, split_and_merge(turns, cut=energy_cut(audio, sr))
        )

        view.stage(2)
        texts = transcribe(audio, sr, chunks, MODELS / "parakeet-uk", view.set_fraction)
        view.finish_stage()

    texts = [c for c in texts if c[3]]  # drop chunks with no recognised speech
    outputs = [(".txt", to_txt, True), (".srt", to_srt, args.srt)]
    outputs.append((".json", to_json, args.json))
    for suffix, render, wanted in outputs:
        if wanted:
            src.with_suffix(suffix).write_text(render(texts) + "\n")
    took = clock(time.monotonic() - started)
    print(f"Done in {took} → {tilde(src.with_suffix('.txt'))}")
