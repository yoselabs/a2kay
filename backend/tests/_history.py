"""`RecordingHistory`: `GitHistory` with only the `git commit` replaced, for the unit path-shape tables.

The refuse-list (`_screen`), the LFS hold-back decision, the trailers, the path
relativising and the lock all run as in production; `_commit_paths` records the commit
instead of forking git. It works on a vault with no `.git`: the vault counts as tracked and
LFS as ready, so every write goes down the path a production vault with git-lfs takes. The
hold-back for a missing git-lfs is covered on real git (`tests/services/history/test_history_lfs.py`).

There is no repository to ask, so `log` and `read_at` know nothing and the dirty tree is
`status` (empty unless a test hands one in).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, override

from a2kay.services.history.commits import GitHistory

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

    import git_porcelain as git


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
        return f"{len(self.commits):040x}"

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


__all__ = ["Recorded", "RecordingHistory"]
