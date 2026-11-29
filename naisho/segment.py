from collections.abc import Callable

Turn = tuple[float, float, str]


def split_and_merge(
    turns: list[Turn],
    max_len: float = 20.0,
    min_gap: float = 0.5,
    min_len: float = 0.3,
    cut: Callable[[float, float], float] = lambda _lo, hi: hi,
) -> list[Turn]:
    """Merge same-speaker turns closer than min_gap, drop turns shorter than
    min_len, then split turns longer than max_len. `cut(lo, hi)` picks the
    split time inside the window [lo, hi]."""
    merged: list[Turn] = []
    for s, e, spk in sorted(turns):
        if merged and merged[-1][2] == spk and s - merged[-1][1] < min_gap:
            merged[-1] = (merged[-1][0], max(e, merged[-1][1]), spk)
        else:
            merged.append((s, e, spk))

    out: list[Turn] = []
    for s, e, spk in merged:
        if e - s < min_len:
            continue
        while e - s > max_len:
            t = cut(s + max_len / 2, s + max_len)
            out.append((s, t, spk))
            s = t
        out.append((s, e, spk))
    return out


def find_gaps(
    chunks: list[Turn], duration: float, min_len: float = 0.8, max_len: float = 20.0
) -> list[tuple[float, float]]:
    """Stretches not covered by any chunk, split into windows of at most max_len.
    Diarization leaves some real speech uncovered, so these are transcribed too."""
    gaps: list[tuple[float, float]] = []
    t = 0.0
    for s, e, _ in sorted(chunks) + [(duration, duration, "")]:
        if s - t >= min_len:
            while s - t > max_len:
                gaps.append((t, t + max_len))
                t += max_len
            gaps.append((t, s))
        t = max(t, e)
    return gaps


def attach_speaker(gaps: list[tuple[float, float]], chunks: list[Turn]) -> list[Turn]:
    """Label each gap with the speaker of the chunk before it (else the first)."""
    ordered = sorted(chunks)
    out: list[Turn] = []
    for s, e in gaps:
        before = [spk for _, ce, spk in ordered if ce <= s + 1e-9]
        out.append((s, e, before[-1] if before else ordered[0][2]))
    return out
