"""Framed live status for the terminal: one row per pipeline stage."""

import os
import sys
from pathlib import Path

from rich.cells import cell_len
from rich.console import Console
from rich.control import Control
from rich.live import Live
from rich.panel import Panel
from rich.progress import BarColumn, Progress, ProgressColumn, Task, TextColumn
from rich.segment import ControlType
from rich.table import Column
from rich.text import Text

from . import brand
from .progress import clock

STAGES = ("Preparing audio", "Finding speakers", "Transcribing")
TITLE_FRAME = 6  # cells the panel border and padding take around the title
BAR_COLOR = "default"  # the terminal's own text color, on light and dark


def status_console() -> Console:
    """The stderr console for live status, set up for how Naisho is being run."""
    if not sys.stdout.isatty():  # piped or redirected: only the Done line
        return Console(stderr=True, quiet=True, force_terminal=False)
    if os.environ.get("NO_COLOR"):
        # No escape codes means no redrawing: the panel prints once, at the end.
        return Console(stderr=True, force_terminal=False, force_interactive=False)
    return Console(stderr=True)


def tilde(path: Path) -> str:
    """The path with the home folder written as ~."""
    home = Path.home()
    return f"~/{path.relative_to(home)}" if path.is_relative_to(home) else str(path)


def _redraw_in_place(live: Live) -> None:
    """Draw each new frame over the old one instead of blanking it first.

    rich erases every line before it redraws. A terminal that paints mid-update then
    shows the last line, the privacy tag, empty, so it blinks.
    """
    erasing = live.process_renderables

    def process(renderables):
        output = erasing(renderables)
        redraw = len(renderables) == 1 and isinstance(renderables[0], Control)
        if redraw and live.console.is_interactive:  # output starts with cursor moves
            moves = output[0].segment.control
            keep = [m for m in moves if m[0] != ControlType.ERASE_IN_LINE]
            output[0] = Control(*keep)
        return output

    live.process_renderables = process


class _Mark(ProgressColumn):
    def render(self, task: Task) -> Text:
        if task.finished:
            return Text("✔", style=brand.ACCENT)
        return Text("●" if task.started else "○")


class _Bar(BarColumn):
    """Neutral colors; pulses only while a running stage has nothing to report."""

    def __init__(self):
        super().__init__(
            bar_width=18,
            complete_style=BAR_COLOR,
            finished_style=BAR_COLOR,
            pulse_style="grey70",  # the pulse blends colors, so it needs a real one
        )

    def render(self, task: Task):
        bar = super().render(task)
        bar.pulse = task.started and not task.completed
        return bar


class _Percent(ProgressColumn):
    def render(self, task: Task) -> Text:
        # The spaces widen the gap on both sides of this column.
        return Text(f" {task.percentage:3.0f}% " if task.completed else "")


class _Time(ProgressColumn):
    """Time left while running, time taken once done."""

    def render(self, task: Task) -> Text:
        if task.finished:
            return Text(clock(task.finished_time or 0))
        if not task.started:
            return Text("")
        if task.completed and task.time_remaining is not None:
            return Text(f"{clock(task.time_remaining)} left")
        return Text(clock(task.elapsed or 0))


class StatusView(Progress):
    def __init__(self, name: str, console: Console | None = None):
        # Set first: Progress renders during its own setup.
        self.name = name
        self.details = ""  # audio length and estimate, once known
        self._output = console or status_console()
        self._current: int | None = None
        super().__init__(
            _Mark(),
            TextColumn("{task.description}   "),
            _Bar(),
            # Fixed widths keep every frame the same size, so each one covers the last.
            _Percent(table_column=Column(min_width=len(" 100% "), no_wrap=True)),
            _Time(table_column=Column(min_width=len("99:59 left"), no_wrap=True)),
            console=self._output,
        )
        _redraw_in_place(self.live)
        self._rows = [self.add_task(s, total=1.0, start=False) for s in STAGES]

    def _title(self) -> Text:
        """Kana, file name and details; only the name is cut to fit the terminal."""
        start = Text.assemble((brand.NAME_KANA, brand.ACCENT), " ── ")
        end = f" · {self.details}" if self.details else ""
        name = Text(self.name)
        room = self._output.width - TITLE_FRAME - start.cell_len - cell_len(end)
        name.truncate(max(1, room), overflow="ellipsis")
        return Text.assemble(start, name, end)

    def get_renderables(self):
        yield Panel(
            self.make_tasks_table(self.tasks),
            title=self._title(),
            title_align="left",
            subtitle=Text(brand.PRIVACY_TAG, style="dim"),
            subtitle_align="right",
            expand=False,
        )

    def stage(self, index: int) -> None:
        self.finish_stage()
        self._current = self._rows[index]
        self.start_task(self._current)

    def set_fraction(self, fraction: float) -> None:
        # Held below 100% until finish_stage: work continues after the last report.
        if self._current is not None:
            self.update(self._current, completed=min(fraction, 0.99))

    def finish_stage(self) -> None:
        if self._current is not None:
            self.update(self._current, completed=1.0)
            self._current = None
