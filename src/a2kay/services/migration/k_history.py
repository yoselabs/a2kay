"""When each K file was first committed — the ground truth for a migrated entity's ``created``.

K is a frozen git repository. One ``git log --reverse --name-status`` read, with rename
detection, gives each path the date it was first added, a renamed path inheriting its old
name's date (02-time-and-order §5.5, 08 D7). A folder's date is its earliest file's, so a
container entity whose ``k_source`` names a folder gets the date its first file arrived.

Read-only: ``log`` is the only git command this runs.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from git_porcelain import is_repo, run_git

if TYPE_CHECKING:
    from pathlib import Path

#: Marks a commit header line in the log this module asks for.
_HEADER = "\x00"


@dataclass(frozen=True)
class KHistory:
    """First-add dates per path (files and every folder above them), and the root commit's."""

    first_added: dict[str, datetime]
    root: datetime | None

    def added(self, rel: str) -> datetime | None:
        """When ``rel`` (a file or a folder, a ``#fragment`` ignored) first appeared."""
        return self.first_added.get(rel.split("#", 1)[0].strip("/"))


def _ancestors(path: str) -> list[str]:
    parts = path.split("/")
    return ["/".join(parts[:i]) for i in range(1, len(parts) + 1)]


def _record(first: dict[str, datetime], path: str, when: datetime) -> None:
    for key in _ancestors(path):
        held = first.get(key)
        if held is None or when < held:
            first[key] = when


def parse_log(text: str) -> KHistory:
    """The history a ``log --reverse --name-status --format=%x00%aI`` printed."""
    first: dict[str, datetime] = {}
    root: datetime | None = None
    when: datetime | None = None
    for line in text.splitlines():
        if line.startswith(_HEADER):
            when = datetime.fromisoformat(line[1:].strip()).astimezone(UTC)
            root = root or when
            continue
        parts = line.split("\t")
        if when is None or len(parts) < 2:
            continue
        status = parts[0][:1]
        if status in {"A", "C"}:
            _record(first, parts[-1], when)
        elif status == "R" and len(parts) == 3:
            # A renamed path keeps the date its old name arrived.
            _record(first, parts[2], first.get(parts[1], when))
        elif status == "M" and parts[1] not in first:
            # A path whose add the log did not show (a shallow or grafted history).
            _record(first, parts[1], when)
    return KHistory(first_added=first, root=root)


def read_history(root: Path) -> KHistory | None:
    """The K repository's first-add dates, or ``None`` when ``root`` is not a git repo."""
    if not is_repo(root):
        return None
    text = run_git(root, "-c", "core.quotepath=false", "log", "--reverse", "--name-status", "-M", "--format=%x00%aI")
    return parse_log(text)


__all__ = ["KHistory", "parse_log", "read_history"]
