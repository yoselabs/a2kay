"""A damaged derived store is set aside and rebuilt, never repaired — the shelf's sqlite-sidecar.

The graph and search sidecars are read models of the vault (``indexes``), both SQLite; the
vault holds the truth. Found while serving, the damage is not fixed in that process: the
store is marked, the caller is told to restart, and the next start sets the file aside
before opening it (``sqlite_sidecar.prepare``). a2kay's part is the reason in the mark.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlite_sidecar
from sqlite_sidecar import MARK_SUFFIX, needs_rebuild, prepare, set_aside

if TYPE_CHECKING:
    from pathlib import Path


def mark_for_rebuild(path: Path | None) -> None:
    """Ask the next start to rebuild the store at ``path`` from the vault (no-op in memory)."""
    sqlite_sidecar.mark_for_rebuild(path, reason="index drift: rebuild from the vault")


__all__ = ["MARK_SUFFIX", "mark_for_rebuild", "needs_rebuild", "prepare", "set_aside"]
