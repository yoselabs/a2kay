from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path


def recent_log(log: Path, *, days: int = 3, min_lines: int = 3000, today: date | None = None) -> Path:
    today = today or date.today()  # noqa: DTZ011
    dated = ((_day(path, log), path) for path in log.parent.glob(f"{log.name}.*"))
    rolled = sorted(((day, path) for day, path in dated if day is not None), reverse=True)
    newest_first: list[str] = []
    lines = 0
    for day, path in [(today, log), *rolled]:
        if not path.exists() or ((today - day).days >= days and lines >= min_lines):
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        newest_first.append(text)
        lines += text.count("\n")
    view = log.with_name("daemon-recent.log")
    view.write_text("".join(reversed(newest_first)), encoding="utf-8")
    return view


def _day(path: Path, log: Path) -> date | None:
    try:
        return datetime.strptime(path.name.removeprefix(f"{log.name}."), "%Y-%m-%d").date()  # noqa: DTZ007
    except ValueError:
        return None


__all__ = ["recent_log"]
