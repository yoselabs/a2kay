"""Which files of a source corpus a migration may look at (k-delta-migration D4).

Exclusion is decided from the path alone, before any file is opened: the corpus holds
folders the vault owner keeps private, and a tool that reads a file to decide whether it
may read it has already read it. Patterns come from a file kept outside the code repo,
because they name real folders.

A pattern is an ``fnmatch`` glob over the path relative to the source root (``*`` crosses
``/``). A trailing ``/`` means the folder and everything under it.
"""

from __future__ import annotations

import os
from fnmatch import fnmatch
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator
    from pathlib import Path

#: Folders that are never knowledge: tool state, dependencies, caches.
_SKIPPED_PARTS = frozenset({"node_modules", "site-packages", "__pycache__"})


def _skipped(part: str) -> bool:
    return part.startswith(".") or part in _SKIPPED_PARTS


class SourceScope:
    def __init__(self, root: Path, exclude: Iterable[str] = ()) -> None:
        self.root = root
        self._patterns = tuple(p.strip() for p in exclude if p.strip())

    @classmethod
    def from_file(cls, root: Path, rules: Path | None) -> SourceScope:
        """Patterns one per line; blank lines and ``#`` comments ignored."""
        if rules is None:
            return cls(root)
        lines = rules.read_text(encoding="utf-8").splitlines()
        return cls(root, [line for line in lines if not line.lstrip().startswith("#")])

    def excluded(self, rel: str) -> bool:
        parts = rel.split("/")
        if any(_skipped(p) for p in parts):
            return True
        for pattern in self._patterns:
            if pattern.endswith("/"):
                folder = pattern.rstrip("/")
                if any(fnmatch("/".join(parts[:i]), folder) for i in range(1, len(parts) + 1)):
                    return True
            elif fnmatch(rel, pattern):
                return True
        return False

    def walk(self, tops: Iterable[str]) -> Iterator[tuple[str, bool]]:
        """``(path, excluded)`` for every file under ``tops``. Reads nothing.

        Tool folders (dot-folders, dependencies, caches) are not descended at all: they are
        not part of the corpus, and one research folder holds a whole virtualenv.
        """
        for top in tops:
            for dirpath, dirnames, filenames in os.walk(self.root / top):
                dirnames[:] = sorted(d for d in dirnames if not _skipped(d))
                base = os.path.relpath(dirpath, self.root).replace(os.sep, "/")
                for name in sorted(filenames):
                    rel = f"{base}/{name}"
                    yield rel, self.excluded(rel)

    def files(self, tops: Iterable[str]) -> Iterator[str]:
        """Every file under ``tops`` not excluded, as a path relative to the root. Reads nothing."""
        return (rel for rel, excluded in self.walk(tops) if not excluded)

    def excluded_count(self, tops: Iterable[str]) -> int:
        """How many files under ``tops`` are excluded. Lists names only, opens none."""
        return sum(1 for _, excluded in self.walk(tops) if excluded)


__all__ = ["SourceScope"]
