"""Live speech recognition for the mind map: ~45 s windows from a microphone, or
from a recording played as if it were one.

Prints one JSON line per window: {"t0", "t1", "text", "asr_s"}, then {"end": true}.
Usage:
  python feed.py --mic [DEVICE] [--window 45]             # Ctrl-C ends the meeting
  python feed.py in.m4a [--window 45] [--realtime] [--limit MIN]
DEVICE is an AVFoundation audio input index (ffmpeg -f avfoundation
-list_devices true -i ""); the default is the system default input. Microphone
audio is kept in memory only until its window is transcribed.
"""

import argparse
import json
import os
import queue
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")

from naisho.audio import energy_cut, pad_to  # noqa: E402
from naisho.cli import MODELS, _load  # noqa: E402
from naisho.segment import split_and_merge  # noqa: E402
from naisho.transcribe import MAX_NEW_TOKENS, MIN_SECONDS, _quiet  # noqa: E402

SR = 16000


def windows(duration: float, size: float, cut) -> list[tuple[float, float]]:
    """Consecutive windows of about `size` s, each ending at a quiet moment."""
    out, t = [], 0.0
    while duration - t > size * 1.3:
        end = cut(t + size * 0.8, t + size * 1.2)
        out.append((t, end))
        t = end
    return out + [(t, duration)]


class Recognizer:
    """Parakeet, loaded once."""

    def __init__(self) -> None:
        import torch
        from transformers import AutoModelForTDT, AutoProcessor

        _quiet()
        self.torch = torch
        # Live, the GPU is busy with the map model: sharing it made Parakeet 10-50x
        # slower (17-93 s per window). NAISHO_ASR_DEVICE=cpu keeps it off the GPU.
        mps = torch.backends.mps.is_available()
        self.device = os.environ.get("NAISHO_ASR_DEVICE", "mps" if mps else "cpu")
        self.proc = AutoProcessor.from_pretrained(str(MODELS / "parakeet-uk"))
        model = AutoModelForTDT.from_pretrained(str(MODELS / "parakeet-uk"))
        self.model = model.eval().to(self.device)

    def text(self, audio: np.ndarray, t0: float, t1: float, cut) -> str:
        """Text of audio[t0:t1] (seconds), in chunks of at most 20 s."""
        texts = []
        for s, e, _ in split_and_merge([(t0, t1, "")], cut=cut):
            seg = pad_to(audio[int(s * SR) : int(e * SR)], SR, MIN_SECONDS)
            inputs = self.proc(audio=[seg], sampling_rate=SR, return_tensors="pt")
            with self.torch.no_grad():
                ids = self.model.generate(
                    **inputs.to(self.device), max_new_tokens=MAX_NEW_TOKENS
                ).sequences
            texts.append(self.proc.batch_decode(ids, skip_special_tokens=True)[0])
        return " ".join(t.strip() for t in texts if t.strip())


def emit(asr: Recognizer, audio, t0, t1, cut, offset: float = 0.0) -> None:
    tick = time.monotonic()
    text = asr.text(audio, t0, t1, cut)
    line = {"t0": round(offset + t0, 2), "t1": round(offset + t1, 2), "text": text}
    line["asr_s"] = round(time.monotonic() - tick, 2)
    line["at"] = round(time.time(), 1)  # when the text was ready: map lag
    print(json.dumps(line, ensure_ascii=False), flush=True)


def from_file(asr: Recognizer, path: Path, size: float, realtime: bool, limit) -> None:
    audio, sr = _load(path)
    assert sr == SR
    if limit:
        audio = audio[: int(limit * 60 * SR)]
    cut = energy_cut(audio, SR)
    started = time.monotonic()
    for t0, t1 in windows(len(audio) / SR, size, cut):
        if realtime:  # the window is only "recorded" once the clock reaches t1
            time.sleep(max(0.0, t1 - (time.monotonic() - started)))
        emit(asr, audio, t0, t1, cut)


def from_mic(asr: Recognizer, device: str, size: float) -> None:
    """Record until Ctrl-C. Each window ends at the quietest moment between 0.8
    and 1.2 window lengths; the rest starts the next window."""
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "fatal",
           "-f", "avfoundation", "-i", f":{device}",
           "-ac", "1", "-ar", str(SR), "-af", "highpass=f=80",
           "-f", "f32le", "-"]  # fmt: skip
    # Ctrl-C or a stop signal ends the meeting, also when started in the
    # background (which ignores Ctrl-C) or by an app (which sends SIGTERM).
    signal.signal(signal.SIGINT, signal.default_int_handler)
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    # ffmpeg ignores Ctrl-C (new session) and is stopped below.
    rec = subprocess.Popen(cmd, stdout=subprocess.PIPE, start_new_session=True)
    # A thread drains the microphone all the time. Reading it only between
    # transcriptions let ffmpeg's pipe fill up while Parakeet worked, and speech
    # was lost (a 20-minute meeting gave 10.6 minutes of text).
    chunks: queue.SimpleQueue = queue.SimpleQueue()

    def drain() -> None:
        while data := rec.stdout.read(SR * 4):  # one second of float32
            chunks.put(np.frombuffer(data, np.float32))

    threading.Thread(target=drain, daemon=True).start()
    buf, offset = np.zeros(0, np.float32), 0.0

    def take() -> np.ndarray:
        parts = [buf]
        while not chunks.empty():
            parts.append(chunks.get())
        return np.concatenate(parts)

    print(f"listening on input {device}; Ctrl-C ends", file=sys.stderr, flush=True)
    try:
        while rec.poll() is None:
            buf = take()
            if len(buf) < size * 1.2 * SR:
                time.sleep(0.5)
                continue
            cut = energy_cut(buf, SR)
            end = cut(size * 0.8, size * 1.2)
            emit(asr, buf, 0.0, end, cut, offset)
            buf, offset = buf[int(end * SR) :], offset + end
    except KeyboardInterrupt:
        pass
    finally:
        rec.terminate()
        rec.wait()
    time.sleep(0.2)  # the drain thread's last second
    buf = take()
    while len(buf) >= size * 1.2 * SR:  # what was recorded but not yet transcribed
        cut = energy_cut(buf, SR)
        end = cut(size * 0.8, size * 1.2)
        emit(asr, buf, 0.0, end, cut, offset)
        buf, offset = buf[int(end * SR) :], offset + end
    if len(buf) > 2 * SR:  # the last words
        emit(asr, buf, 0.0, len(buf) / SR, energy_cut(buf, SR), offset)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("input", type=Path, nargs="?")
    ap.add_argument("--mic", nargs="?", const="default", help="record this input")
    ap.add_argument("--window", type=float, default=45.0)
    ap.add_argument("--realtime", action="store_true", help="wait for the clock")
    ap.add_argument("--limit", type=float, help="stop after this many minutes")
    args = ap.parse_args()
    if not args.mic and not args.input:
        ap.error("give a recording or --mic")

    started = time.monotonic()
    asr = Recognizer()
    if args.mic:
        from_mic(asr, args.mic, args.window)
    else:
        from_file(asr, args.input, args.window, args.realtime, args.limit)
    print(json.dumps({"end": True}), flush=True)
    print(f"feed done in {time.monotonic() - started:.0f} s", file=sys.stderr)


if __name__ == "__main__":
    main()
