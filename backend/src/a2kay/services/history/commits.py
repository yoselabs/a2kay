"""History — every vault change in git, without anyone asking (server-owned-history D2, D5, D8).

The write scope hands :meth:`GitHistory.record` the exact paths one outermost write touched;
the watcher, boot recovery and the daily sweep hand :meth:`GitHistory.record_dirty` a
selector over the dirty tree. Both commit with the server's own identity (author = the
principal, committer = ``a2kay``), skip hooks, and never stage a path on the refuse-list.

Every step that writes the repository holds :func:`git_write_lock` (a2kay-mzfh): a2kay's
own writers wait for each other instead of racing on git's ``index.lock``.

Recording is best-effort by contract: the file on disk is the truth, so a failed commit is
retried three times, then logged and never raised into the write that caused it. Its paths
are queued, history reports ``degraded`` with them as ``pending``, and the next commit makes
them first, under their own label. A held ``index.lock`` (an outside git) is left alone;
removing it could corrupt a live git.

:class:`NullHistory` is the adapter for a vault with no history (tests, the memory store).
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import git_porcelain as git

from a2kay.core.secret_names import SECRET_NAME_PATTERNS, secret_pattern
from a2kay.core.vault import vault_paths
from a2kay.core.vault.layout import gitattributes_current
from a2kay.services.history.write_lock import git_write_lock

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from a2kay.core.writes.write_scope import Change, WriteScope

_log = logging.getLogger(__name__)

#: Basenames that never enter history, matched case-insensitively in any folder (D5, D23).
#: The secret-file list itself (secret-names): a verb refuses these names before it writes,
#: so for a verb's paths this is a backstop; it catches files put in the vault by hand.
REFUSED_PATTERNS: tuple[str, ...] = SECRET_NAME_PATTERNS

COMMITTER = git.Identity("a2kay", "a2kay@a2kay.invalid")

#: Server git calls (commit, merge, fetch, push, and their LFS halves) skip client-side hooks
#: (vault-history) and never start git's background maintenance: ``--no-verify`` stops neither
#: ``post-commit`` nor ``pre-push`` (git-lfs installs both), and a commit or a fetch would
#: otherwise spawn ``maintenance run --auto`` beside the server's next write.
SERVER_COMMIT_CONFIG: dict[str, str] = {"core.hooksPath": "/dev/null", "maintenance.auto": "false"}


def refused(rel: str) -> bool:
    """True when ``rel``'s file name is a secret file's (see :mod:`a2kay.core.secret_names`)."""
    return secret_pattern(rel) is not None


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
    #: git-lfs is not available: binary attachments are refused and left uncommitted.
    lfs_missing: bool = False
    #: Paths left uncommitted because only LFS may commit them and it is missing.
    lfs_skipped: tuple[str, ...] = ()
    #: `.gitattributes` lacks the current a2kay region; `a2kay init` refreshes it.
    attributes_stale: bool = False
    #: Paths whose commit was given up; the next commit makes them first.
    pending: tuple[str, ...] = ()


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

    def lfs_ready(self) -> bool: ...

    def binaries_allowed(self) -> bool: ...


@dataclass(frozen=True)
class _Queued:
    """A commit given up, kept to be made first by the next commit."""

    paths: tuple[str, ...]
    label: str
    principal: str
    trailers: tuple[tuple[str, str], ...]


@dataclass
class _State:
    degraded: bool = False
    attempts: int = 0
    last_error: str | None = None
    refused: dict[str, None] = field(default_factory=dict)
    lfs_skipped: dict[str, None] = field(default_factory=dict)
    queued: list[_Queued] = field(default_factory=list)


class GitHistory:
    """History in the vault's own git repository."""

    def __init__(self, vault: Path, *, retries: int = 3, retry_delay: float = 0.2) -> None:
        self._vault = vault
        self._retries = retries
        self._delay = retry_delay
        self._state = _State()
        # None until the first commit asks; then whether git LFS is configured in the vault.
        self._lfs: bool | None = None
        # Resolved on the first commit, when the vault is known to be a repository.
        self._merge_head: Path | None = None

    @property
    def vault(self) -> Path:
        return self._vault

    def _tracked(self) -> bool:
        return git.is_repo(self._vault)

    # --- git LFS (attachments-behind-a-blob-store D5) -------------------------------

    def lfs_ready(self) -> bool:
        """True when LFS is configured in the vault's repository; configures it on first ask.

        Every commit asks first, so the filter is in place before any binary is staged: a
        ``filter=lfs`` attribute alone, with no filter configured, commits raw bytes. A
        failure to configure is not cached, so the next commit retries.
        """
        if self._lfs is None and self._tracked():
            try:
                self._lfs = git.lfs_setup(self._vault, ambient=os.environ)
            except git.GitError as exc:
                _log.warning("history: could not configure git LFS: %s", exc)
                return False
            if self._lfs:
                self._state.lfs_skipped.clear()
            else:
                _log.error("history: git-lfs is not installed; binary attachments are refused and not committed")
        return bool(self._lfs)

    def reset_lfs(self) -> None:
        """Forget what is known about LFS; the next commit checks again."""
        self._lfs = None

    def binaries_allowed(self) -> bool:
        """False when a binary attachment written now could not be committed through LFS."""
        return not self._tracked() or self.lfs_ready()

    def _hold_back_lfs(self, paths: list[str]) -> list[str]:
        """``paths`` minus those only LFS may commit, when LFS is not ready (never raw)."""
        if self.lfs_ready():
            return paths
        present = [p for p in paths if (self._vault / p).exists()]
        owned: set[str] = git.lfs_paths(self._vault, present, ambient=os.environ) if present else set()
        for path in owned:
            if path not in self._state.lfs_skipped:
                _log.warning("history: left %s uncommitted: git-lfs is missing", path)
            self._state.lfs_skipped[path] = None
        return [p for p in paths if p not in owned]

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
        # One hold over the status and the commit: no other writer changes the tree between.
        try:
            with git_write_lock(self._vault):
                for entry in self._status():
                    paths = [entry.path] if entry.orig_path is None else [entry.orig_path, entry.path]
                    (chosen if select(entry) else skipped).extend(paths)
                refused_now = tuple(p for p in chosen if refused(p))
                keep = self._screen(chosen)
                commit = self._commit(keep, label, principal, (*trailers, ("A2kay-Principal", principal))) if keep else None
        except git.GitError as exc:
            # The lock was not had in time; the dirty tree waits for the next batch.
            self._fail(None, exc)
            return DirtyResult(commit=None)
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
        """Commit ``paths``, after any commit given up before; queue them when git refuses."""
        job = _Queued(tuple(paths), label, principal, tuple(trailers))
        try:
            with git_write_lock(self._vault):
                return self._commit_held(job)
        except git.GitError as exc:
            # Another writer held the vault's git past the lock's timeout.
            self._fail(job, exc)
            return None

    def _commit_held(self, job: _Queued) -> str | None:
        try:
            paths = self._hold_back_lfs(list(job.paths))
        except git.GitError as exc:
            self._fail(job, exc)
            return None
        if not paths:
            return None
        job = _Queued(tuple(paths), job.label, job.principal, job.trailers)
        if self._merging():
            # A merge of the remote conflicted and locks the knowledge base; a commit now
            # would conclude that merge with markers in it (D34). The sync that finishes
            # the merge commits the resolution.
            _log.info("history: %r not committed while a merge is in progress", job.label)
            return None
        while self._state.queued:
            # What was given up goes first, under its own label and author. A path a later
            # change touched again holds that change's content now, so it goes with that one.
            first = self._state.queued[0]
            later = {p for queued in (*self._state.queued[1:], job) for p in queued.paths}
            own = tuple(p for p in first.paths if p not in later)
            if own:
                try:
                    self._attempt(_Queued(own, first.label, first.principal, first.trailers))
                except git.GitError as exc:
                    self._fail(job, exc)
                    return None
            self._state.queued.pop(0)
            _log.info("history: made the commit %r given up before (%d of its paths)", first.label, len(own))
        try:
            sha = self._attempt(job)
        except git.GitError as exc:
            self._fail(job, exc)
            return None
        self._state.degraded = False
        self._state.last_error = None
        return sha

    def _attempt(self, job: _Queued) -> str | None:
        """One commit, retried; raises the last :class:`git.GitError` when every try failed."""
        last: git.GitError | None = None
        for attempt in range(1, self._retries + 1):
            self._state.attempts = attempt
            try:
                return self._commit_paths(list(job.paths), job.label, _author(job.principal), job.trailers)
            except git.GitError as exc:
                last = exc
                if attempt < self._retries and self._delay:
                    time.sleep(self._delay * attempt)
        raise last or git.GitError("history: no commit attempt is configured")

    def _fail(self, job: _Queued | None, exc: git.GitError) -> None:
        """A commit given up: queue it (never silently untracked) and report degraded."""
        if job is not None:
            self._state.queued.append(job)
        self._state.degraded = True
        self._state.last_error = str(exc)
        what = f"{job.label!r} queued for the next commit" if job is not None else "of the dirty tree left for the next batch"
        _log.error("history: commit %s: %s", what, exc)

    def _commit_paths(self, paths: list[str], label: str, author: git.Identity, trailers: Iterable[tuple[str, str]]) -> str | None:
        """Run the one ``git commit``: the only step the use-case gate replaces (use-case-layer
        design §3a-revised). The refuse-list, the LFS hold-back, the trailers and the lock
        all run before it."""
        return git.commit_paths(
            self._vault,
            paths,
            label,
            author=author,
            committer=COMMITTER,
            trailers=trailers,
            config=SERVER_COMMIT_CONFIG,
            ambient=os.environ,
        )

    def _status(self) -> list[git.StatusEntry]:
        # `git status` rewrites the index under `index.lock` when it can: a writer too.
        with git_write_lock(self._vault):
            return git.status(self._vault, ambient=os.environ)

    def _merging(self) -> bool:
        if self._merge_head is None:
            found = git.git_dir(self._vault)
            if found is None:
                return False
            self._merge_head = found / "MERGE_HEAD"
        return self._merge_head.exists()

    def log(self, uri: str, *, limit: int = 20) -> list[git.Commit]:
        """Every commit naming ``uri`` in an ``A2kay-Entity`` trailer, newest first."""
        if not self._tracked():
            return []
        return git.log_grep(self._vault, f"^A2kay-Entity: {_regex_literal(uri)}$", limit=limit, ambient=os.environ)

    def read_at(self, rel: str, rev: str) -> str | None:
        return git.show_at(self._vault, rel, rev, ambient=os.environ) if self._tracked() else None

    def dirty(self) -> list[git.StatusEntry]:
        return self._status() if self._tracked() else []

    def health(self) -> HistoryHealth:
        return HistoryHealth(
            tracked=self._tracked(),
            degraded=self._state.degraded,
            attempts=self._state.attempts,
            last_error=self._state.last_error,
            refused=tuple(self._state.refused),
            lfs_missing=self._lfs is False,
            lfs_skipped=tuple(self._state.lfs_skipped),
            attributes_stale=self._tracked() and not gitattributes_current(self._vault),
            pending=tuple(dict.fromkeys(p for job in self._state.queued for p in job.paths)),
        )


def _regex_literal(text: str) -> str:
    return "".join("\\" + ch if ch in r".^$*+?()[]{}|\\" else ch for ch in text)


# --- history outside a verb call ---------------------------------------------------

RECOVERED = "recovered: uncommitted changes found at startup"
EXTERNAL_EDIT = "external edit"
WORKSPACE = "workspace"
#: An untracked file above this size is left for the owner to decide on (D4, D21).
SWEEP_CAP_BYTES = 1024 * 1024


def edited_by_hand(entry: git.StatusEntry) -> bool:
    """A path an owner edits by hand that a2kay understands: entity markdown or its own
    config tree. What the watcher batch commits (D9)."""
    return vault_paths.is_indexable(entry.path) or vault_paths.is_attachment(entry.path) or entry.path.startswith(".a2kay/")


@dataclass(frozen=True)
class SweepReport:
    """What the daily workspace sweep committed, and what it left out and why."""

    commit: str | None
    at: datetime
    too_large: tuple[str, ...] = ()
    refused: tuple[str, ...] = ()


async def _dirty_commit(scope: WriteScope, history: History, label: str, select: Callable[[git.StatusEntry], bool]) -> DirtyResult:
    # The scope holds the write guard: a verb in progress finishes and commits its own
    # paths first, so this batch never takes a half-written verb's files.
    async with scope(label=label, principal="fs"):
        return await asyncio.to_thread(history.record_dirty, label, principal="fs", select=select)


async def recover_at_boot(scope: WriteScope, history: History) -> DirtyResult:
    """Commit what a crash or a stopped server left dirty, before anything else writes (D22).

    Tracked modifications and hand-editable paths only; other untracked files wait for the
    workspace sweep, so a tree left dirty by scratch files does not recover on every boot.
    """
    return await _dirty_commit(scope, history, RECOVERED, lambda e: e.tracked or edited_by_hand(e))


async def commit_external_edits(scope: WriteScope, history: History) -> DirtyResult:
    """The watcher's batch: one commit of every hand-edited path left dirty (D9)."""
    return await _dirty_commit(scope, history, EXTERNAL_EDIT, edited_by_hand)


async def sweep_workspace(scope: WriteScope, history: History, *, vault: Path | None = None, cap: int = SWEEP_CAP_BYTES) -> SweepReport:
    """Commit everything else as one "workspace" commit (D20, D21).

    A tracked path is staged whatever its size — it is in history already, and leaving
    its change out would keep the tree dirty for ever. An untracked path is staged only up
    to ``cap``; larger ones are reported, never staged.
    """
    root = vault or getattr(history, "vault", None)
    too_large: list[str] = []

    def keep(entry: git.StatusEntry) -> bool:
        if entry.tracked or root is None:
            return True
        try:
            size = (root / entry.path).stat().st_size
        except OSError:
            return True
        # Only a pointer enters git for a path LFS owns: the cap is about repository size.
        if size > cap and not (history.lfs_ready() and git.lfs_paths(root, [entry.path], ambient=os.environ)):
            too_large.append(entry.path)
            return False
        return True

    result = await _dirty_commit(scope, history, WORKSPACE, keep)
    return SweepReport(commit=result.commit, at=datetime.now(UTC), too_large=tuple(too_large), refused=result.refused)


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

    def lfs_ready(self) -> bool:
        return False

    def binaries_allowed(self) -> bool:
        return True


__all__ = [
    "COMMITTER",
    "EXTERNAL_EDIT",
    "RECOVERED",
    "REFUSED_PATTERNS",
    "SERVER_COMMIT_CONFIG",
    "WORKSPACE",
    "DirtyResult",
    "GitHistory",
    "History",
    "HistoryHealth",
    "NullHistory",
    "SweepReport",
    "commit_external_edits",
    "edited_by_hand",
    "recover_at_boot",
    "refused",
    "sweep_workspace",
]
