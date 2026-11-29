import subprocess

import numpy as np
import pytest

from naisho.audio import energy_cut, pad_to, to_wav

SR = 16000


def test_energy_cut_picks_quietest_point():
    audio = np.ones(SR * 4, dtype="float32")
    audio[int(2.5 * SR) : int(2.6 * SR)] = 0.0
    cut = energy_cut(audio, SR)
    assert 2.5 <= cut(2.0, 3.0) <= 2.6


def test_energy_cut_stays_inside_window():
    audio = np.random.default_rng(0).normal(size=SR * 4).astype("float32")
    assert 1.0 <= energy_cut(audio, SR)(1.0, 2.0) <= 2.0


def test_pad_to_centres_short_audio_in_silence():
    seg = np.ones(SR, dtype="float32")
    out = pad_to(seg, SR, 2.0)
    assert len(out) == 2 * SR
    assert out[: SR // 2].sum() == 0 and out[SR // 2 : SR // 2 + SR].min() == 1


def test_pad_to_leaves_long_audio_alone():
    seg = np.ones(3 * SR, dtype="float32")
    assert pad_to(seg, SR, 2.0) is seg


def test_ffmpeg_errors_pass_through_python_so_the_panel_can_make_room(tmp_path, capsys):
    broken = tmp_path / "broken.m4a"
    broken.write_text("not audio")

    with pytest.raises(subprocess.CalledProcessError):
        to_wav(broken, tmp_path / "out.wav")

    assert "Error opening input" in capsys.readouterr().err
