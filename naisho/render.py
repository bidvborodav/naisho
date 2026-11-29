import json

Chunk = tuple[float, float, str, str]


def _labels(chunks: list[Chunk]) -> dict[str, str]:
    names: dict[str, str] = {}
    for _, _, spk, _ in chunks:
        names.setdefault(spk, f"Speaker {len(names) + 1}")
    return names


def _hms(t: float) -> str:
    return f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}:{int(t % 60):02d}"


def _srt_time(t: float) -> str:
    ms = round(t * 1000)
    return f"{_hms(ms / 1000)},{ms % 1000:03d}"


def to_txt(chunks: list[Chunk]) -> str:
    names = _labels(chunks)
    return "\n".join(f"[{_hms(s)}] {names[spk]}: {text}" for s, _, spk, text in chunks)


def to_srt(chunks: list[Chunk]) -> str:
    names = _labels(chunks)
    return "\n\n".join(
        f"{i}\n{_srt_time(s)} --> {_srt_time(e)}\n{names[spk]}: {text}"
        for i, (s, e, spk, text) in enumerate(chunks, 1)
    )


def to_json(chunks: list[Chunk]) -> str:
    names = _labels(chunks)
    return json.dumps(
        [
            {"start": s, "end": e, "speaker": names[spk], "text": text}
            for s, e, spk, text in chunks
        ],
        ensure_ascii=False,
        indent=2,
    )
