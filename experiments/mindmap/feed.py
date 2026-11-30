"""Play a recording as if it were a live microphone.

Prints one JSON line per ~45 s window: {"t0", "t1", "text", "asr_s"}.
Usage: python feed.py in.m4a [--window 45] [--realtime] [--limit MIN]
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")

from naisho.audio import energy_cut, pad_to  # noqa: E402
from naisho.cli import MODELS, _load  # noqa: E402
from naisho.segment import split_and_merge  # noqa: E402
from naisho.transcribe import MAX_NEW_TOKENS, MIN_SECONDS, _quiet  # noqa: E402


def windows(duration: float, size: float, cut) -> list[tuple[float, float]]:
    """Consecutive windows of about `size` s, each ending at a quiet moment."""
    out, t = [], 0.0
    while duration - t > size * 1.3:
        end = cut(t + size * 0.8, t + size * 1.2)
        out.append((t, end))
        t = end
    return out + [(t, duration)]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("input", type=Path)
    ap.add_argument("--window", type=float, default=45.0)
    ap.add_argument("--realtime", action="store_true", help="wait for the clock")
    ap.add_argument("--limit", type=float, help="stop after this many minutes")
    args = ap.parse_args()

    import torch

    _quiet()
    from transformers import AutoModelForTDT, AutoProcessor

    audio, sr = _load(args.input)
    if args.limit:
        audio = audio[: int(args.limit * 60 * sr)]
    cut = energy_cut(audio, sr)
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    proc = AutoProcessor.from_pretrained(str(MODELS / "parakeet-uk"))
    model = AutoModelForTDT.from_pretrained(str(MODELS / "parakeet-uk"))
    model = model.eval().to(device)

    started = time.monotonic()
    for t0, t1 in windows(len(audio) / sr, args.window, cut):
        if args.realtime:  # the window is only "recorded" once the clock reaches t1
            time.sleep(max(0.0, t1 - (time.monotonic() - started)))
        tick = time.monotonic()
        texts = []
        for s, e, _ in split_and_merge([(t0, t1, "")], cut=cut):
            seg = pad_to(audio[int(s * sr) : int(e * sr)], sr, MIN_SECONDS)
            inputs = proc(audio=[seg], sampling_rate=sr, return_tensors="pt")
            with torch.no_grad():
                ids = model.generate(
                    **inputs.to(device), max_new_tokens=MAX_NEW_TOKENS
                ).sequences
            texts.append(proc.batch_decode(ids, skip_special_tokens=True)[0].strip())
        line = {"t0": round(t0, 2), "t1": round(t1, 2), "text": " ".join(texts)}
        line["asr_s"] = round(time.monotonic() - tick, 2)
        print(json.dumps(line, ensure_ascii=False), flush=True)
    print(f"feed done in {time.monotonic() - started:.0f} s", file=sys.stderr)


if __name__ == "__main__":
    main()
