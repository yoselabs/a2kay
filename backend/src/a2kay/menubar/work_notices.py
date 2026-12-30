from __future__ import annotations

import logging
import subprocess
from typing import TYPE_CHECKING

from atomic_io import atomic_write_text
from pydantic import TypeAdapter

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path

    from a2kay.wire.models.intro import JobWarning

_IDENTITIES = TypeAdapter(set[tuple[str, str]])
_log = logging.getLogger(__name__)
_NOTIFICATION_SCRIPT = """on run argv
    display notification (item 1 of argv) with title "a2kay — work needs attention"
end run
"""


def new_warnings(warnings: Sequence[JobWarning], seen: set[tuple[str, str]]) -> list[JobWarning]:
    remaining = []
    identities = set(seen)
    for warning in warnings:
        identity = (warning.subject, warning.code)
        if identity not in identities:
            remaining.append(warning)
            identities.add(identity)
    return remaining


def notify_macos(message: str) -> None:
    try:
        subprocess.run(["/usr/bin/osascript", "-", message], input=_NOTIFICATION_SCRIPT, text=True, check=True, timeout=5.0)
    except (OSError, subprocess.SubprocessError):
        _log.exception("macOS notification failed; warning remains in the menu")


class WarningMonitor:
    def __init__(self, path: Path, read: Callable[[], list[JobWarning]], notify: Callable[[str], None]) -> None:
        self._path, self._read, self._notify = path, read, notify
        self.lines: tuple[str, ...] = ()
        self._seen: set[tuple[str, str]] = set()
        try:
            self._seen = _IDENTITIES.validate_json(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            pass
        except ValueError:
            _log.warning("unreadable menu-bar warning state at %s; starting over", path)

    def poll(self) -> None:
        warnings = self._read()
        self.lines = tuple(w.message for w in warnings)
        new = new_warnings(warnings, self._seen)
        current = {(w.subject, w.code) for w in warnings}
        if current != self._seen:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(self._path, _IDENTITIES.dump_json(current).decode())
            self._seen = current
        for warning in new:
            self._notify(warning.message)
