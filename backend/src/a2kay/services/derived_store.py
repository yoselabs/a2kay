from __future__ import annotations

from typing import TYPE_CHECKING

import sqlite_sidecar
from sqlite_sidecar import MARK_SUFFIX, needs_rebuild, prepare, set_aside

if TYPE_CHECKING:
    from pathlib import Path


def mark_for_rebuild(path: Path | None) -> None:
    sqlite_sidecar.mark_for_rebuild(path, reason="index drift: rebuild from the vault")


__all__ = ["MARK_SUFFIX", "mark_for_rebuild", "needs_rebuild", "prepare", "set_aside"]
