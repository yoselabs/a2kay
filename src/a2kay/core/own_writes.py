"""What a2kay itself just wrote, so the fs-watcher can drop its echo (unblock-the-loop D1).

The write scope records each path it touched, with the sha256 of its bytes (``None`` once
removed), when its outermost scope exits. The watcher asks :meth:`OwnWrites.matches` per
path of a burst: a path whose bytes are still exactly what a2kay wrote is a2kay's own echo.
A hand edit changes the bytes, so it never matches; a record also expires after
``ttl`` seconds, so a stale one cannot hide anything for long.
"""

from __future__ import annotations

import hashlib
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

_TTL_S = 30.0


def digest(path: Path) -> str | None:
    """sha256 of the file's bytes, or ``None`` when it does not exist."""
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except (FileNotFoundError, IsADirectoryError, NotADirectoryError):
        return None


class OwnWrites:
    """Vault-relative path -> (digest, recorded at). Loop-thread only."""

    def __init__(self, vault: Path, *, ttl: float = _TTL_S) -> None:
        self.vault = vault
        self._ttl = ttl
        self._seen: dict[str, tuple[str | None, float]] = {}

    def record(self, rels: Iterable[str]) -> None:
        now = time.monotonic()
        # Paths the watcher never asks about (filtered kinds, no watcher at all) expire here.
        self._seen = {rel: entry for rel, entry in self._seen.items() if now - entry[1] <= self._ttl}
        for rel in rels:
            self._seen[rel] = (digest(self.vault / rel), now)

    def matches(self, rel: str) -> bool:
        """True (and the record consumed) when ``rel`` on disk is still what a2kay wrote."""
        entry = self._seen.pop(rel, None)
        if entry is None:
            return False
        wrote, at = entry
        if time.monotonic() - at > self._ttl:
            return False
        return digest(self.vault / rel) == wrote


__all__ = ["OwnWrites", "digest"]
