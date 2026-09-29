"""History — every vault change in git, without anyone asking (server-owned-history D2, D5, D8).

The write scope hands :meth:`GitHistory.record` the exact paths one outermost write touched;
the watcher, boot recovery and the daily sweep hand :meth:`GitHistory.record_dirty` a
selector over the dirty tree. Both commit with the server's own identity (author = the
principal, committer = ``a2kay``), skip hooks, and never stage a path on the refuse-list.

Recording is best-effort by contract: the file on disk is the truth, so a failed commit is
retried three times, then logged and reported as ``degraded`` — never raised into the write
that caused it. A held ``index.lock`` is left alone; removing it could corrupt a live git.

:class:`NullHistory` is the adapter for a vault with no history (tests, the memory store).
"""

from __future__ import annotations

import fnmatch
import logging
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Protocol

import git_porcelain as git

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from a2kay.core.write_scope import Change

_log = logging.getLogger(__name__)

#: Basenames that never enter history, matched case-insensitively (D5, D23). A path is
#: refused when any pattern matches its file name, in any folder.
REFUSED_PATTERNS: tuple[str, ...] = (
    ".env*",
    ".envrc",
    "*secret*",
    "*token*",
    "credentials*",
    "*.pem",
    "*.key",
    "id_rsa*",
)

COMMITTER = git.Identity("a2kay", "a2kay@a2kay.invalid")


def refused(rel: str) -> bool:
    """True when ``rel``'s file name matches the refuse-list."""
    name = PurePosixPath(rel).name.lower()
    return any(fnmatch.fnmatchcase(name, pattern) for pattern in REFUSED_PATTERNS)


def _author(principal: str) -> git.Identity:
    local = "".join(ch if ch.isalnum() or ch in "-._" else "-" for ch in principal)
    return git.Identity(principal, f"{local}@a2kay.invalid")


@dataclass(frozen=True)
class HistoryHealth:
    """What history can say about itself without touching the network."""

    tracked: bool
    degraded: bool = False
    attempts: int = 0
    last_error: str | None = None
    refused: tuple[str, ...] = ()


@dataclass(frozen=True)
class DirtyResult:
    """What one :meth:`History.record_dirty` did: the commit, and what it left out and why."""

    commit: str | None
    refused: tuple[str, ...] = ()
    skipped: tuple[str, ...] = ()


class History(Protocol):
    """The history port. The write scope depends only on :meth:`record`."""

    def record(self, change: Change) -> str | None: ...

    def record_dirty(
        self, label: str, *, principal: str, select: Callable[[git.StatusEntry], bool], trailers: Iterable[tuple[str, str]] = ()
    ) -> DirtyResult: ...

    def log(self, uri: str, *, limit: int = 20) -> list[git.Commit]: ...

    def read_at(self, rel: str, rev: str) -> str | None: ...

    def dirty(self) -> list[git.StatusEntry]: ...

    def health(self) -> HistoryHealth: ...


@dataclass
class _State:
    degraded: bool = False
    attempts: int = 0
    last_error: str | None = None
    refused: dict[str, None] = field(default_factory=dict)


class GitHistory:
    """History in the vault's own git repository."""

    def __init__(self, vault: Path, *, retries: int = 3, retry_delay: float = 0.2) -> None:
        self._vault = vault
        self._retries = retries
        self._delay = retry_delay
        self._state = _State()
        # Commits run off the event loop (asyncio.to_thread); the watcher and the sweep
        # may run beside a verb's commit, and git's own index lock would refuse one of them.
        self._lock = threading.Lock()

    @property
    def vault(self) -> Path:
        return self._vault

    def _tracked(self) -> bool:
        return git.is_repo(self._vault)

    def record(self, change: Change) -> str | None:
        """Commit exactly ``change.paths`` (minus refused ones). None when nothing changed,
        when the vault is not a repository, or when committing failed (see :meth:`health`)."""
        if not change.paths or not self._tracked():
            return None
        keep = self._screen(change.paths)
        if not keep:
            return None
        trailers = change.trailers
        if not any(key == "A2kay-Principal" for key, _ in trailers):
            trailers = (*trailers, ("A2kay-Principal", change.principal))
        return self._commit(keep, change.label, change.principal, trailers)

    def record_dirty(
        self, label: str, *, principal: str, select: Callable[[git.StatusEntry], bool], trailers: Iterable[tuple[str, str]] = ()
    ) -> DirtyResult:
        """Commit every dirty path ``select`` keeps, as one commit labelled ``label``."""
        if not self._tracked():
            return DirtyResult(commit=None)
        chosen: list[str] = []
        skipped: list[str] = []
        for entry in git.status(self._vault):
            paths = [entry.path] if entry.orig_path is None else [entry.orig_path, entry.path]
            (chosen if select(entry) else skipped).extend(paths)
        refused_now = tuple(p for p in chosen if refused(p))
        keep = self._screen(chosen)
        commit = self._commit(keep, label, principal, (*trailers, ("A2kay-Principal", principal))) if keep else None
        return DirtyResult(commit=commit, refused=refused_now, skipped=tuple(skipped))

    def _relative(self, path: str) -> str | None:
        """``path`` relative to the vault; an absolute path outside it is not history's."""
        if not Path(path).is_absolute():
            return path
        try:
            return Path(path).resolve().relative_to(self._vault.resolve()).as_posix()
        except ValueError:
            return None

    def _screen(self, paths: Iterable[str]) -> list[str]:
        keep: list[str] = []
        for raw in dict.fromkeys(paths):
            path = self._relative(raw)
            if path is None:
                continue
            if refused(path):
                if path not in self._state.refused:
                    _log.warning("history: refused to stage %s (refuse-list)", path)
                self._state.refused[path] = None
            else:
                keep.append(path)
        return keep

    def _commit(self, paths: list[str], label: str, principal: str, trailers: Iterable[tuple[str, str]]) -> str | None:
        last: git.GitError | None = None
        with self._lock:
            for attempt in range(1, self._retries + 1):
                self._state.attempts = attempt
                try:
                    sha = git.commit_paths(self._vault, paths, label, author=_author(principal), committer=COMMITTER, trailers=trailers)
                except git.GitError as exc:
                    last = exc
                    if attempt < self._retries and self._delay:
                        time.sleep(self._delay * attempt)
                    continue
                self._state.degraded = False
                self._state.last_error = None
                return sha
        self._state.degraded = True
        self._state.last_error = str(last)
        _log.error("history: commit %r failed after %d attempts: %s", label, self._retries, last)
        return None

    def log(self, uri: str, *, limit: int = 20) -> list[git.Commit]:
        """Every commit naming ``uri`` in an ``A2kay-Entity`` trailer, newest first."""
        if not self._tracked():
            return []
        return git.log_grep(self._vault, f"^A2kay-Entity: {_regex_literal(uri)}$", limit=limit)

    def read_at(self, rel: str, rev: str) -> str | None:
        return git.show_at(self._vault, rel, rev)

    def dirty(self) -> list[git.StatusEntry]:
        return git.status(self._vault) if self._tracked() else []

    def health(self) -> HistoryHealth:
        return HistoryHealth(
            tracked=self._tracked(),
            degraded=self._state.degraded,
            attempts=self._state.attempts,
            last_error=self._state.last_error,
            refused=tuple(self._state.refused),
        )


def _regex_literal(text: str) -> str:
    return "".join("\\" + ch if ch in r".^$*+?()[]{}|\\" else ch for ch in text)


class NullHistory:
    """No history: records nothing, knows nothing. For the memory store and tests."""

    def record(self, change: Change) -> str | None:
        del change
        return None

    def record_dirty(
        self, label: str, *, principal: str, select: Callable[[git.StatusEntry], bool], trailers: Iterable[tuple[str, str]] = ()
    ) -> DirtyResult:
        del label, principal, select, trailers
        return DirtyResult(commit=None)

    def log(self, uri: str, *, limit: int = 20) -> list[git.Commit]:
        del uri, limit
        return []

    def read_at(self, rel: str, rev: str) -> str | None:
        del rel, rev
        return None

    def dirty(self) -> list[git.StatusEntry]:
        return []

    def health(self) -> HistoryHealth:
        return HistoryHealth(tracked=False)


__all__ = ["COMMITTER", "REFUSED_PATTERNS", "DirtyResult", "GitHistory", "History", "HistoryHealth", "NullHistory", "refused"]
