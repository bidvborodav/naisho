import pytest

from naisho.progress import clock, diar_fraction, estimate_seconds, headline


def test_clock_shows_total_minutes_and_seconds():
    assert clock(8.4) == "0:08"
    assert clock(3833) == "63:53"


def test_estimate_is_shorter_in_fast_mode():
    assert estimate_seconds(3400, fast=False) == pytest.approx(400)
    assert estimate_seconds(3600, fast=True) == pytest.approx(300)


def test_headline_gives_the_audio_length_and_the_estimate():
    assert headline(3833, fast=False) == "63:53 audio · about 8 min"


def test_headline_never_promises_zero_minutes():
    assert "about 1 min" in headline(5, fast=False)


def test_diarization_fraction_weights_embeddings_over_segmentation():
    assert diar_fraction("segmentation", 5, 10) == pytest.approx(0.05)
    assert diar_fraction("segmentation", 10, 10) == pytest.approx(0.1)
    assert diar_fraction("embeddings", 5, 10) == pytest.approx(0.55)


def test_diarization_fraction_is_capped_when_a_batch_overshoots():
    assert diar_fraction("segmentation", 32, 13) == pytest.approx(0.1)


def test_diarization_fraction_ignores_steps_without_progress():
    assert diar_fraction("segmentation", None, None) is None
    assert diar_fraction("speaker_counting", None, None) is None
