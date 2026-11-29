import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import numpy as np

FRAME = 0.05  # seconds


def to_wav(src: Path, dst: Path) -> None:
    """Convert to 16 kHz mono wav. No loudnorm: it made pyannote miss real speech."""
    done = subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", str(src), "-ac", "1", "-ar", "16000",
         "-af", "highpass=f=80", str(dst)],
        stderr=subprocess.PIPE,
        text=True,
        errors="replace",
    )  # fmt: skip
    # Written from Python, so a live status panel can move out of the way.
    sys.stderr.write(done.stderr)
    done.check_returncode()


def energy_cut(audio: np.ndarray, sr: int) -> Callable[[float, float], float]:
    """Return a cut(lo, hi) that picks the lowest-energy moment in [lo, hi]."""
    n = int(FRAME * sr)

    def cut(lo: float, hi: float) -> float:
        a, b = int(lo * sr), int(hi * sr)
        frames = (b - a) // n
        if frames < 1:
            return hi
        rms = np.sqrt((audio[a : a + frames * n].reshape(frames, n) ** 2).mean(axis=1))
        return lo + (int(rms.argmin()) + 0.5) * FRAME

    return cut


def pad_to(audio: np.ndarray, sr: int, seconds: float) -> np.ndarray:
    """Centre short audio in silence. Parakeet makes things up on clips under
    ~2 s; padding to 2 s measurably reduces that (docs/short-chunks.md)."""
    missing = int(seconds * sr) - len(audio)
    if missing <= 0:
        return audio
    return np.pad(audio, (missing // 2, missing - missing // 2))


def rms(audio: np.ndarray, sr: int, start: float, end: float) -> float:
    seg = audio[int(start * sr) : int(end * sr)]
    return float(np.sqrt((seg**2).mean())) if len(seg) else 0.0
