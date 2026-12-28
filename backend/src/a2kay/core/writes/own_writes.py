from __future__ import annotations

import hashlib
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

_TTL_S = 30.0


def digest(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except (FileNotFoundError, IsADirectoryError, NotADirectoryError):
        return None


class OwnWrites:
    def __init__(self, vault: Path, *, ttl: float = _TTL_S) -> None:
        self.vault = vault
        self._ttl = ttl
        self._seen: dict[str, tuple[str | None, float]] = {}

    def record(self, rels: Iterable[str]) -> None:
        now = time.monotonic()
        self._seen = {rel: entry for rel, entry in self._seen.items() if now - entry[1] <= self._ttl}
        for rel in rels:
            self._seen[rel] = (digest(self.vault / rel), now)

    def matches(self, rel: str) -> bool:
        entry = self._seen.pop(rel, None)
        if entry is None:
            return False
        wrote, at = entry
        if time.monotonic() - at > self._ttl:
            return False
        return digest(self.vault / rel) == wrote


__all__ = ["OwnWrites", "digest"]
