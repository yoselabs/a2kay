"""A derived store whose indexes drifted is set aside and rebuilt, never repaired.

The graph and search sidecars are read models of the vault (``indexes``). The search
file is SQLite and is set aside the same way when it is corrupt (sqlite-search). DuckDB can
leave one with ART indexes missing rows the table holds (duckdb/duckdb#26106: a WAL
replayed after an unclean exit, then checkpointed by a normal close); the next delete of
those rows is fatal. A PRIMARY KEY or UNIQUE index cannot be dropped and rebuilt, so the
file cannot be fixed in place — and it never needs to be: the vault holds the truth.

Found while serving, the damage cannot be fixed in that process either: DuckDB
invalidates the database after the fatal. The store is marked, the caller is told to
restart, and the next start sets the file aside before opening it.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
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
    """Move the store file and its WAL out of the way, keep them for a post-mortem, and
    clear the mark. Returns where they went. The next open starts an empty store."""
    stamp = (at or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")
    moved: list[Path] = []
    # DuckDB keeps `<name>.wal`; SQLite keeps `<name>-wal` and `<name>-shm`.
    for src in (path, *(path.with_name(path.name + sfx) for sfx in (".wal", "-wal", "-shm"))):
        if src.exists():
            dst = src.with_name(f"{src.name}.corrupt-{stamp}")
            src.rename(dst)
            moved.append(dst)
    _mark(path).unlink(missing_ok=True)
    return moved


def remove(path: Path) -> None:
    """Delete a store no code opens any more: the file, its DuckDB WAL and its mark.

    Never a ``.corrupt-*`` copy: those were kept for a post-mortem on purpose.
    """
    for src in (path, path.with_name(path.name + ".wal"), _mark(path)):
        src.unlink(missing_ok=True)


__all__ = ["MARK_SUFFIX", "mark_for_rebuild", "needs_rebuild", "remove", "set_aside"]
