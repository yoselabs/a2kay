"""The notice an automatic migration leaves for the next agent session (epic a2kay-0fw0, design 4).

``a2kay serve`` migrates a lossless older vault by itself; nobody watches. It writes one sentence beside the history
status. Every operator surface shows it as an alert; the first tool result an agent session gets carries it, and
that read drops it. An unread notice stays across a restart: it is a file, not memory.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from atomic_io import atomic_write_text

if TYPE_CHECKING:
    from pathlib import Path

NOTICE_FILE = "migration-notice.txt"

#: Short sha length in the sentence, as ``git log --oneline`` shows it.
SHORT_SHA = 8


def notice_path(status_path: Path) -> Path:
    """The notice file, beside the history status it is shown with."""
    return status_path.with_name(NOTICE_FILE)


def sentence(recorded: int | None, now: int, files: int, commit: str) -> str:
    """What the notice says: the format change, how many files it touched, the commit that holds it."""
    before = "none" if recorded is None else recorded
    return f"migrated format {before} to {now}, {files} files, commit {commit[:SHORT_SHA]}"


def raise_notice(status_path: Path, text: str) -> None:
    """Leave ``text`` for the next agent session; a second automatic migration before a read says both."""
    path = notice_path(status_path)
    earlier = peek(status_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, f"{earlier}; {text}" if earlier else text)


def peek(status_path: Path) -> str | None:
    """The unread notice, or ``None``; reading it here does not drop it."""
    try:
        return notice_path(status_path).read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def take(status_path: Path) -> str | None:
    """The unread notice, dropped as it is read, or ``None``."""
    text = peek(status_path)
    if text is not None:
        notice_path(status_path).unlink(missing_ok=True)
    return text


__all__ = ["NOTICE_FILE", "notice_path", "peek", "raise_notice", "sentence", "take"]
