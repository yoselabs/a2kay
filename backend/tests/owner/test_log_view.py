"""What "Open logs" shows: the last few days of the daily log files, or a few thousand lines if that is more (owner/log_view.py)."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

import pytest

from a2kay.owner.log_view import recent_log

if TYPE_CHECKING:
    from pathlib import Path

_TODAY = date(2026, 11, 17)


def _day(folder: Path, day: int, lines: int) -> None:
    name = "daemon.log" if day == 17 else f"daemon.log.2026-11-{day:02d}"
    (folder / name).write_text("".join(f"d{day} line {n}\n" for n in range(lines)))


@pytest.mark.parametrize(
    ("days_with_lines", "min_lines", "shown_days"),
    [
        # Plenty of lines: only the last 3 days (17, 16, 15).
        ({17: 50, 16: 50, 15: 50, 14: 50, 13: 50}, 100, [15, 16, 17]),
        # Quiet days: the lines floor reaches further back than 3 days.
        ({17: 5, 16: 5, 15: 5, 14: 5, 13: 5, 12: 5}, 20, [14, 15, 16, 17]),
        # A burst today alone clears the floor and the 3 days still hold.
        ({17: 500, 16: 1, 15: 1, 14: 1}, 100, [15, 16, 17]),
        # Only today exists.
        ({17: 3}, 100, [17]),
    ],
    ids=["the-days-rule", "the-lines-floor", "days-win-over-a-burst", "only-today"],
)
def test_the_view_holds_the_last_days_or_the_lines_floor_whichever_reaches_further(
    tmp_path: Path, days_with_lines: dict[int, int], min_lines: int, shown_days: list[int]
) -> None:
    for day, lines in days_with_lines.items():
        _day(tmp_path, day, lines)
    view = recent_log(tmp_path / "daemon.log", days=3, min_lines=min_lines, today=_TODAY)
    text = view.read_text()
    assert sorted({int(line.split()[0][1:]) for line in text.splitlines()}) == shown_days
    assert text.index(f"d{shown_days[0]} line 0") <= text.index(f"d{shown_days[-1]} line 0")  # oldest first


def test_the_view_is_its_own_file_and_the_logs_are_untouched(tmp_path: Path) -> None:
    _day(tmp_path, 17, 3)
    before = (tmp_path / "daemon.log").read_text()
    view = recent_log(tmp_path / "daemon.log", today=_TODAY)
    assert view.parent == tmp_path
    assert view.name not in {"daemon.log", "daemon.crash.log"}
    assert not view.name.startswith("daemon.log.")  # never mistaken for a rolled day
    assert (tmp_path / "daemon.log").read_text() == before


def test_no_log_yet_gives_an_empty_view(tmp_path: Path) -> None:
    assert recent_log(tmp_path / "daemon.log", today=_TODAY).read_text() == ""
