"""A damaged derived store is set aside and rebuilt, never repaired.

The graph and search sidecars are read models of the vault (``indexes``), both SQLite. A
corrupt file is not fixed in place — and it never needs to be: the vault holds the truth.

Found while serving, the damage is not fixed in that process either: the store is
marked, the caller is told to restart, and the next start sets the file aside before
opening it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.services import sqlite_sidecar

if TYPE_CHECKING:
    from datetime import datetime
    from pathlib import Path

#: Beside the store file: "rebuild this before opening it".
MARK_SUFFIX = ".rebuild"


def _mark(path: Path) -> Path:
    return path.with_name(path.name + MARK_SUFFIX)


def mark_for_rebuild(path: Path | None) -> None:
    """Ask the next start to rebuild the store at ``path`` (no-op for an in-memory one)."""
    if path is not None:
        _mark(path).write_text("index drift: rebuild from the vault before opening\n", encoding="utf-8")


def needs_rebuild(path: Path) -> bool:
    return _mark(path).exists()


def set_aside(path: Path, *, at: datetime | None = None) -> list[Path]:
    """Move the store file and its ``-wal``/``-shm`` out of the way, keep them for a
    post-mortem, and clear the mark. Returns where they went. The next open starts empty."""
    moved = sqlite_sidecar.set_aside(path, at=at)
    _mark(path).unlink(missing_ok=True)
    return moved


def remove(path: Path) -> None:
    """Delete a DuckDB store no code opens any more: the file, its ``.wal`` and its mark.

    Never a ``.corrupt-*`` copy: those were kept for a post-mortem on purpose.
    """
    for src in (path, path.with_name(path.name + ".wal"), _mark(path)):
        src.unlink(missing_ok=True)


__all__ = ["MARK_SUFFIX", "mark_for_rebuild", "needs_rebuild", "remove", "set_aside"]
