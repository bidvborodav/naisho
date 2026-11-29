from naisho.segment import attach_speaker, find_gaps, split_and_merge


def test_merges_same_speaker_small_gap():
    turns = [(0.0, 2.0, "A"), (2.3, 4.0, "A")]
    assert split_and_merge(turns) == [(0.0, 4.0, "A")]


def test_keeps_gap_at_or_above_threshold():
    turns = [(0.0, 2.0, "A"), (2.5, 4.0, "A")]
    assert split_and_merge(turns) == turns


def test_does_not_merge_different_speakers():
    turns = [(0.0, 2.0, "A"), (2.1, 4.0, "B")]
    assert split_and_merge(turns) == turns


def test_drops_short_turns():
    turns = [(0.0, 2.0, "A"), (2.0, 2.2, "B"), (5.0, 6.0, "A")]
    assert split_and_merge(turns) == [(0.0, 2.0, "A"), (5.0, 6.0, "A")]


def test_merge_happens_before_drop():
    # two 0.2 s fragments become one 0.5 s turn and survive
    turns = [(0.0, 0.2, "A"), (0.3, 0.5, "A")]
    assert split_and_merge(turns) == [(0.0, 0.5, "A")]


def test_splits_long_turn_with_default_cut():
    out = split_and_merge([(0.0, 50.0, "A")], max_len=20.0)
    assert out == [(0.0, 20.0, "A"), (20.0, 40.0, "A"), (40.0, 50.0, "A")]


def test_split_uses_custom_cut_point():
    out = split_and_merge([(0.0, 30.0, "A")], max_len=20.0, cut=lambda lo, _hi: lo)
    assert out == [(0.0, 10.0, "A"), (10.0, 30.0, "A")]


def test_chunks_never_exceed_max_len():
    out = split_and_merge([(0.0, 61.3, "A")], max_len=20.0)
    assert all(e - s <= 20.0 for s, e, _ in out)
    assert out[0][0] == 0.0 and out[-1][1] == 61.3


def test_find_gaps_returns_uncovered_stretches():
    chunks = [(2.0, 4.0, "A"), (10.0, 11.0, "B")]
    assert find_gaps(chunks, duration=20.0) == [(0.0, 2.0), (4.0, 10.0), (11.0, 20.0)]


def test_find_gaps_ignores_short_gaps_and_splits_long_ones():
    chunks = [(0.0, 5.0, "A"), (5.5, 6.0, "A")]
    assert find_gaps(chunks, duration=50.0, max_len=20.0) == [
        (6.0, 26.0),
        (26.0, 46.0),
        (46.0, 50.0),
    ]


def test_attach_speaker_uses_previous_chunk_else_first():
    chunks = [(2.0, 4.0, "A"), (10.0, 11.0, "B")]
    gaps = [(0.0, 2.0), (4.0, 10.0), (11.0, 20.0)]
    assert attach_speaker(gaps, chunks) == [
        (0.0, 2.0, "A"),
        (4.0, 10.0, "A"),
        (11.0, 20.0, "B"),
    ]
