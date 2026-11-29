from collections.abc import Callable
from pathlib import Path

import numpy as np

from .progress import diar_fraction
from .segment import Turn

# Share of the 10 s window pyannote advances by; its default is 0.1.
FAST_STEP = 0.2


def diarize(
    audio: np.ndarray,
    sr: int,
    model_dir: Path,
    num_speakers: int | None,
    fast: bool,
    on_progress: Callable[[float], None],
) -> list[Turn]:
    import torch
    from pyannote.audio import Pipeline

    device = torch.device("mps" if torch.backends.mps.is_available() else "cpu")
    pipe = Pipeline.from_pretrained(str(model_dir)).to(device)
    if fast:  # no public setting once the pipeline is loaded
        pipe._segmentation.step = FAST_STEP * pipe._segmentation.duration

    def hook(step, _artifact, total=None, completed=None, **_):
        done = diar_fraction(step, completed, total)
        if done is not None:
            on_progress(done)

    out = pipe(
        {"waveform": torch.from_numpy(audio)[None], "sample_rate": sr},
        num_speakers=num_speakers,
        hook=hook,
    )
    tracks = out.exclusive_speaker_diarization.itertracks(yield_label=True)
    return [(t.start, t.end, spk) for t, _, spk in tracks]
