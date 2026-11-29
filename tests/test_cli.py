import subprocess
import sys
import tempfile

import numpy as np
import pytest
import soundfile as sf

from naisho import brand, cli


@pytest.fixture
def recording(tmp_path):
    folder = tmp_path / "recordings"
    folder.mkdir()
    path = folder / "talk.wav"
    tone = 0.1 * np.sin(np.linspace(0, 2000, 16000, dtype="float32"))
    sf.write(path, tone, 16000)
    return path


@pytest.fixture
def system_tmp(tmp_path, monkeypatch):
    folder = tmp_path / "systmp"
    folder.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    return folder


@pytest.fixture
def models(monkeypatch, system_tmp):
    """Stand-ins for the two model stages; records what they were given."""
    seen = {}

    def diarize(_audio, _sr, _model_dir, num_speakers, fast, on_progress):
        seen.update(speakers=num_speakers, fast=fast, tmp=list(system_tmp.iterdir()))
        on_progress(0.5)
        return [(0.0, 1.0, "SPEAKER_00")]

    def transcribe(_audio, _sr, chunks, _model_dir, on_progress):
        on_progress(1.0)
        return [(s, e, spk, "Привіт") for s, e, spk in chunks]

    monkeypatch.setattr(cli, "diarize", diarize)
    monkeypatch.setattr(cli, "transcribe", transcribe)
    return seen


def _names(folder):
    return sorted(p.name for p in folder.iterdir())


def test_default_run_leaves_only_the_transcript(recording, models, capsys):
    cli.main([str(recording)])

    assert _names(recording.parent) == ["talk.txt", "talk.wav"]
    assert "Привіт" in recording.with_suffix(".txt").read_text()
    assert "Done in" in capsys.readouterr().out
    assert models["fast"] is False and models["speakers"] is None


@pytest.mark.usefixtures("models")
def test_srt_and_json_are_opt_in(recording):
    cli.main([str(recording), "--srt", "--json"])

    assert _names(recording.parent) == [
        "talk.json",
        "talk.srt",
        "talk.txt",
        "talk.wav",
    ]


def test_options_reach_speaker_detection(recording, models):
    cli.main([str(recording), "--fast", "--speakers", "2"])

    assert models["fast"] is True and models["speakers"] == 2


def test_temporary_audio_is_removed_once_loaded(recording, models, system_tmp):
    cli.main([str(recording)])

    assert models["tmp"] == []
    assert list(system_tmp.iterdir()) == []


@pytest.mark.usefixtures("models")
def test_temporary_audio_is_removed_when_conversion_fails(recording, system_tmp):
    recording.write_text("not audio")

    with pytest.raises(subprocess.CalledProcessError):
        cli.main([str(recording)])

    assert list(system_tmp.iterdir()) == []


def test_starting_up_does_not_load_torch():
    code = "import sys, naisho.cli; sys.exit('torch' in sys.modules)"

    assert subprocess.run([sys.executable, "-c", code]).returncode == 0


@pytest.fixture
def terminal(monkeypatch):
    """Call inside a test to pretend a stream is a colour terminal."""
    for name in ("NO_COLOR", "FORCE_COLOR", "TTY_COMPATIBLE", "TTY_INTERACTIVE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.setenv("COLUMNS", "80")

    def attach(*streams):
        for stream in streams:
            monkeypatch.setattr(getattr(sys, stream), "isatty", lambda: True)

    return attach


@pytest.mark.usefixtures("models")
def test_terminal_run_shows_the_panel_while_the_audio_loads(
    recording, capsys, terminal, monkeypatch
):
    terminal("stdout", "stderr")
    load, shown = cli._load, []

    def watched(src):
        shown.append(capsys.readouterr().err)
        return load(src)

    monkeypatch.setattr(cli, "_load", watched)

    cli.main([str(recording)])

    out, err = capsys.readouterr()
    assert "Preparing audio" in shown[0] and "0:01 audio" not in shown[0]
    assert brand.PRIVACY_TAG in err and "0:01 audio" in err
    assert "Done in" in out and "\x1b" not in out


@pytest.mark.usefixtures("models")
def test_redirected_run_prints_only_the_done_line(recording, capsys, terminal):
    terminal("stderr")  # as in `naisho file.m4a > log.txt`

    cli.main([str(recording)])

    out, err = capsys.readouterr()
    assert out == f"Done in 0:00 → {recording.with_suffix('.txt')}\n"
    assert err == ""


@pytest.mark.usefixtures("models")
def test_no_color_prints_no_escape_codes(recording, capsys, terminal, monkeypatch):
    terminal("stdout", "stderr")
    monkeypatch.setenv("NO_COLOR", "1")

    cli.main([str(recording)])

    out, err = capsys.readouterr()
    assert "\x1b" not in out + err
    assert err.count("╭") == 1
    assert "Done in" in out


@pytest.mark.usefixtures("models")
def test_done_line_shortens_the_home_folder(recording, capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))

    cli.main([str(recording)])

    assert "→ ~/recordings/talk.txt\n" in capsys.readouterr().out


@pytest.mark.parametrize("flag", ["--help", "--version"])
def test_help_and_version_start_with_the_header(flag, capsys):
    with pytest.raises(SystemExit) as exit_:
        cli.main([flag])

    assert exit_.value.code == 0
    assert capsys.readouterr().out.startswith(
        "㊙\ufe0e naisho 0.1.0 — private Ukrainian transcription on your Mac\n"
    )
