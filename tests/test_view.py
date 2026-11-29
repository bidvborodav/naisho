import unicodedata
from io import StringIO
from pathlib import Path

import pytest
from rich.cells import cell_len
from rich.console import Console
from rich.progress import Task

from naisho import brand
from naisho.progress import headline
from naisho.view import StatusView, tilde


def _view(name="memo.m4a", width=100, **console):
    return StatusView(name, console=Console(width=width, file=StringIO(), **console))


def _text(view):
    console = Console(record=True, width=view.console.width, file=StringIO())
    console.print(*view.get_renderables())
    return console.export_text()


def _row(view, name):
    return next(line for line in _text(view).splitlines() if name in line)


def _ansi(view):
    view.console.print(*view.get_renderables())
    return view.console.file.getvalue()


def test_new_view_shows_title_and_all_stages_pending():
    view = _view()
    assert "╭─ ないしょ ── memo.m4a ─" in _text(view)
    for name in ("Preparing audio", "Finding speakers", "Transcribing"):
        assert "○" in _row(view, name)


def test_starting_a_stage_finishes_the_previous_one():
    view = _view()
    view.stage(0)
    view.stage(1)
    view.set_fraction(0.45)
    assert "✔" in _row(view, "Preparing audio")
    assert "●" in _row(view, "Finding speakers")
    assert "45%" in _row(view, "Finding speakers")


def test_stage_is_not_done_until_finished():
    view = _view()
    view.stage(2)
    view.set_fraction(1.0)
    assert "●" in _row(view, "Transcribing")
    view.finish_stage()
    assert "✔" in _row(view, "Transcribing")
    assert "100%" in _row(view, "Transcribing")


def test_rows_are_spaced_as_designed():
    view = _view()
    view.stage(0)
    view.finish_stage()
    assert "│ ✔ Preparing audio     " + "━" * 18 + "  100%  0:00" in _text(view)


def test_title_has_name_length_and_estimate_in_order():
    view = _view("Weekly team sync.m4a")
    view.details = headline(1568, fast=False)
    assert _text(view).splitlines()[0] == (
        "╭─ ないしょ ── Weekly team sync.m4a · 26:08 audio · about 3 min ─╮"
    )


def test_file_name_is_shown_literally():
    assert "[draft] a.m4a" in _text(_view("[draft] a.m4a"))


def test_privacy_tag_sits_bottom_right():
    bottom = _text(_view()).splitlines()[-1]
    assert bottom.startswith("╰──")
    assert bottom.endswith(f" {brand.PRIVACY_TAG} ─╯")


LONG = "Quarterly planning workshop with the design team, second session " * 3
CYRILLIC = unicodedata.normalize("NFD", "Нарада щодо йогурту та їжі " * 6)
WIDE = "会議の録音" * 30


@pytest.mark.parametrize("width", [80, 120])
@pytest.mark.parametrize("name", ["a.m4a", LONG, CYRILLIC, WIDE])
def test_borders_stay_aligned_and_the_estimate_stays_visible(width, name):
    view = _view(name, width=width)
    view.details = headline(3833, fast=False)
    view.stage(0)
    lines = _text(view).splitlines()

    widths = {cell_len(line) for line in lines}
    assert len(widths) == 1 and widths.pop() <= width
    assert "63:53 audio · about 8 min ─" in lines[0]
    assert ("…" in lines[0]) == (name != "a.m4a")


def test_check_marks_are_vermilion_and_bars_are_not_green():
    view = _view(force_terminal=True, color_system="truecolor", no_color=False)
    view.stage(0)
    view.stage(1)
    view.set_fraction(0.5)
    out = _ansi(view)

    vermilion = "38;2;235;97;1m"
    assert f"{vermilion}✔" in out and f"{vermilion}ないしょ" in out
    assert f"{vermilion}━" not in out
    for default_bar_color in ("38;2;114;156;31", "38;2;249;38;114"):
        assert default_bar_color not in out


def test_home_folder_is_written_as_a_tilde(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path / "me"))

    assert tilde(tmp_path / "me" / "Downloads" / "a b.txt") == "~/Downloads/a b.txt"
    assert tilde(tmp_path / "meadow" / "a.txt") == str(tmp_path / "meadow" / "a.txt")
    assert tilde(Path("a.txt")) == "a.txt"


ERASE_LINE = "\x1b[2K"


@pytest.fixture
def live_view(monkeypatch):
    monkeypatch.setenv("TERM", "xterm-256color")
    return _view(force_terminal=True, force_interactive=True)


def _written_by(view, action):
    out = view.console.file
    with view:
        out.seek(0)
        out.truncate()
        action()
        return out.getvalue()


def test_a_redraw_never_blanks_the_panel(live_view):
    redraw = _written_by(live_view, live_view.refresh)

    assert brand.PRIVACY_TAG in redraw
    assert ERASE_LINE not in redraw


def test_a_message_printed_during_a_run_clears_the_panel_first(live_view):
    out = _written_by(live_view, lambda: live_view.console.print("a warning"))

    assert ERASE_LINE in out.split("a warning")[0]


def test_panel_keeps_its_width_when_the_time_left_goes_away(monkeypatch):
    monkeypatch.setattr(Task, "time_remaining", property(lambda _: 5999))
    view = _view("a.m4a")
    view.stage(1)
    view.set_fraction(0.5)
    running = _text(view).splitlines()[0]
    assert "99:59 left" in _text(view)

    view.finish_stage()

    assert cell_len(_text(view).splitlines()[0]) == cell_len(running)


def test_panel_keeps_its_width_from_the_first_frame():
    view = _view("a.m4a")
    first = _text(view).splitlines()[0]

    view.stage(0)
    view.finish_stage()

    assert cell_len(_text(view).splitlines()[0]) == cell_len(first)
