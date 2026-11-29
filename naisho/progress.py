"""Pure progress arithmetic, independent of how progress is displayed."""

# Audio seconds processed per wall-clock second on an M1 Pro, whole run.
SPEED = 8.5  # measured on 26, 55 and 64 min recordings
FAST_SPEED = 12.0  # projected from the 2x faster speaker detection

SEGMENTATION_SHARE = 0.1  # of diarization time; embeddings take the rest


def clock(seconds: float) -> str:
    minutes, secs = divmod(round(seconds), 60)
    return f"{minutes}:{secs:02d}"


def estimate_seconds(duration: float, fast: bool) -> float:
    return duration / (FAST_SPEED if fast else SPEED)


def headline(duration: float, fast: bool) -> str:
    minutes = max(1, round(estimate_seconds(duration, fast) / 60))
    return f"{clock(duration)} audio · about {minutes} min"


def diar_fraction(step: str, completed: int | None, total: int | None) -> float | None:
    """Overall diarization progress for a pyannote hook call, else None."""
    if completed is None or not total:
        return None
    done = min(1.0, completed / total)
    if step == "segmentation":
        return SEGMENTATION_SHARE * done
    if step == "embeddings":
        return SEGMENTATION_SHARE + (1 - SEGMENTATION_SHARE) * done
    return None
