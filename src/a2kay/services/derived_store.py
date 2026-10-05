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

#: The SQLite audit log before lean-logs, with its WAL files.
_OLD_AUDIT = frozenset({"audit.sqlite", "audit.sqlite-wal", "audit.sqlite-shm"})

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


def remove_leftovers(derived_root: Path) -> list[Path]:
    """Delete the files no store can read any more; return what went (lean-logs D6).

    Every DuckDB file the earlier stores left — the store, ``.wal``, ``.migrated``,
    ``.rebuild``, ``.corrupt-*``: nothing opens DuckDB now — and the SQLite audit log the
    JSON-lines one replaced. A ``*.sqlite.corrupt-*`` copy of a current store stays.
    """
    if not derived_root.is_dir():
        return []
    gone = [p for p in derived_root.iterdir() if p.is_file() and (".duckdb" in p.name or p.name in _OLD_AUDIT)]
    for path in gone:
        path.unlink(missing_ok=True)
    return gone


__all__ = ["MARK_SUFFIX", "mark_for_rebuild", "needs_rebuild", "remove_leftovers", "set_aside"]
