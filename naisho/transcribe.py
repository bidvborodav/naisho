import logging
from collections.abc import Callable
from pathlib import Path

import numpy as np

from .audio import pad_to
from .render import Chunk
from .segment import Turn

MIN_SECONDS = 2.0
# Above the model's own ceiling for a 20 s chunk (10 per frame, ~250 frames); it
# stops at the end of the audio anyway. Setting it silences a false warning.
MAX_NEW_TOKENS = 3000


def _quiet() -> None:
    """Hide load-time notes that mean nothing to the user."""
    from transformers.utils import logging as hf_logging

    hf_logging.disable_progress_bar()
    logging.getLogger("torch.distributed.elastic.multiprocessing.redirects").addFilter(
        lambda record: "Redirects are currently not supported" not in record.msg
    )


def transcribe(
    audio: np.ndarray,
    sr: int,
    chunks: list[Turn],
    model_dir: Path,
    on_progress: Callable[[float], None],
) -> list[Chunk]:
    import torch

    _quiet()
    from transformers import AutoModelForTDT, AutoProcessor

    device = "mps" if torch.backends.mps.is_available() else "cpu"
    proc = AutoProcessor.from_pretrained(str(model_dir))
    model = AutoModelForTDT.from_pretrained(str(model_dir)).eval().to(device)
    out: list[Chunk] = []
    total = sum(e - s for s, e, _ in chunks)
    done = 0.0
    for s, e, spk in chunks:
        seg = pad_to(audio[int(s * sr) : int(e * sr)], sr, MIN_SECONDS)
        inputs = proc(audio=[seg], sampling_rate=sr, return_tensors="pt").to(device)
        with torch.no_grad():
            ids = model.generate(**inputs, max_new_tokens=MAX_NEW_TOKENS).sequences
        text = proc.batch_decode(ids, skip_special_tokens=True)[0].strip()
        out.append((s, e, spk, text))
        done += e - s
        on_progress(done / total)
    return out
