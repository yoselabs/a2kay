"""`RecordingHistory`: `GitHistory` with only the `git commit` replaced (use-case-layer §3a-revised).

The refuse-list (`_screen`), the LFS hold-back decision, the trailers, the path
relativising and the lock all run as in production; `_commit_paths` records the commit
instead of forking git. It works on a vault with no `.git`: the vault counts as tracked and
LFS as ready, so every write goes down the path a production vault with git-lfs takes. The
hold-back for a missing git-lfs is covered on real git (`tests/services/test_history_lfs.py`).

There is no repository to ask, so `log` and `read_at` know nothing and the dirty tree is
`status` (empty unless a test hands one in).
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING, override

from a2kay.services.history import GitHistory, refused

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

    import git_porcelain as git

    from a2kay.core.write_scope import Change


@dataclass(frozen=True)
class Recorded:
    """One commit history would have made."""

    paths: tuple[str, ...]
    label: str
    author: git.Identity
    trailers: tuple[tuple[str, str], ...]


class RecordingHistory(GitHistory):
    """`GitHistory` that records each commit instead of running git."""

    def __init__(self, vault: Path, *, status: Iterable[git.StatusEntry] = (), retries: int = 3, retry_delay: float = 0.2) -> None:
        super().__init__(vault, retries=retries, retry_delay=retry_delay)
        self.status: list[git.StatusEntry] = list(status)
        self.commits: list[Recorded] = []
        #: Every `record` call: the change a write scope handed over, and the commit it made.
        self.calls: list[tuple[Change, Recorded | None]] = []
        self._last = threading.local()

    @override
    def _tracked(self) -> bool:
        return True

    @override
    def lfs_ready(self) -> bool:
        return True

    @override
    def _commit_paths(self, paths: list[str], label: str, author: git.Identity, trailers: Iterable[tuple[str, str]]) -> str | None:
        made = Recorded(paths=tuple(paths), label=label, author=author, trailers=tuple(trailers))
        self.commits.append(made)
        self._last.made = made
        return f"{len(self.commits):040x}"

    @override
    def record(self, change: Change) -> str | None:
        self._last.made = None
        sha = super().record(change)
        self.calls.append((change, self._last.made))
        return sha

    @override
    def _status(self) -> list[git.StatusEntry]:
        return list(self.status)

    @override
    def log(self, uri: str, *, limit: int = 20) -> list[git.Commit]:
        del uri, limit
        return []

    @override
    def read_at(self, rel: str, rev: str) -> str | None:
        del rel, rev
        return None

    def problems(self) -> list[str]:
        """What a scenario that refuses nothing must not see (§3a-revised, 2): a refused or
        held-back path, degraded history, or a touched path the refuse-list keeps that is not
        in its commit exactly once."""
        health = self.health()
        found: list[str] = []
        if health.refused:
            found.append(f"refused: {list(health.refused)}")
        if health.lfs_skipped:
            found.append(f"held back for LFS: {list(health.lfs_skipped)}")
        if health.degraded:
            found.append(f"degraded: {health.last_error}")
        for change, made in self.calls:
            touched = [rel for rel in dict.fromkeys(self._relative(p) for p in change.paths) if rel is not None and not refused(rel)]
            if not touched:
                continue
            if made is None:
                found.append(f"{change.label!r} touched {touched} and made no commit")
                continue
            found.extend(
                f"{change.label!r}: {rel} is in its commit {made.paths.count(rel)} times" for rel in touched if made.paths.count(rel) != 1
            )
        return found


__all__ = ["Recorded", "RecordingHistory"]
