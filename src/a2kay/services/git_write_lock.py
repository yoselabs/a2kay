"""One writer at a time in a vault's git (a2kay-mzfh).

Every a2kay step that writes the repository — a verb's commit, the watcher's and the sweep's
batches, a sync's merge and its finish, the LFS checkout, and every ``git status`` (which
rewrites the index under ``index.lock`` when it can) — runs inside :func:`git_write_lock`.
Racing on git's own ``index.lock`` instead loses: a commit that meets it fails, and the
file is a plain file that outlives a process that dies holding it.

Two layers, because a ``flock`` belongs to the open file, not the thread:

- a re-entrant thread lock per repository, for the threads of this process (verbs run
  their commits through ``asyncio.to_thread``, beside the watcher and the sync);
- an exclusive ``flock`` on ``a2kay-write.lock`` in the repository's git directory, for
  other processes (the CLI, a second server, a job). The kernel releases it when its
  holder dies, ``kill -9`` included, so there is no stale lock to expire. The descriptor
  is close-on-exec, so a git child does not keep it.

The shelf's ``process-lock`` does not fit: it never waits (a second holder is refused at
once), and it is re-entrant across the whole process, so it would not keep two threads
apart. A wait longer than ``timeout`` raises :class:`git.GitError`, which a commit treats
like any other refusal (retried, then queued).

A vault outside a repository has no git directory: the thread lock alone applies.
"""

from __future__ import annotations

import contextlib
import fcntl
import os
import threading
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import git_porcelain as git

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

LOCK_NAME = "a2kay-write.lock"
#: How long a writer waits for another before giving up; a commit then queues its paths.
TIMEOUT = 60.0
_POLL = 0.05


@dataclass
class _Repo:
    thread: threading.RLock = field(default_factory=threading.RLock)
    depth: int = 0
    fd: int | None = None


_REPOS: dict[Path, _Repo] = {}
_REPOS_GUARD = threading.Lock()


def lock_path(vault: Path) -> Path | None:
    """The lock file of the repository holding ``vault``; None outside one."""
    found = git.git_dir(vault)
    return found / LOCK_NAME if found is not None else None


def _repo(key: Path) -> _Repo:
    with _REPOS_GUARD:
        return _REPOS.setdefault(key, _Repo())


def _flock(path: Path, deadline: float) -> int:
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    msg = f"another process holds {path}"
                    raise git.GitError(msg, retryable=True) from None
                time.sleep(_POLL)
            else:
                return fd
    except BaseException:
        os.close(fd)
        raise


@contextlib.contextmanager
def git_write_lock(vault: Path, *, timeout: float | None = None) -> Generator[None]:
    """Hold the vault's git for one writer: this thread, in this process. Re-entrant.

    Waits up to ``timeout`` seconds (:data:`TIMEOUT` when None), then raises
    :class:`git.GitError`."""
    if timeout is None:
        timeout = TIMEOUT
    path = lock_path(vault)
    key = path.resolve() if path is not None else vault.resolve()
    repo = _repo(key)
    deadline = time.monotonic() + timeout
    if not repo.thread.acquire(timeout=timeout):
        msg = f"another a2kay writer holds the git of {vault}"
        raise git.GitError(msg, retryable=True)
    try:
        if repo.depth == 0 and path is not None:
            repo.fd = _flock(path, deadline)
        repo.depth += 1
        try:
            yield
        finally:
            repo.depth -= 1
            if repo.depth == 0 and repo.fd is not None:
                os.close(repo.fd)  # closing the descriptor drops the flock
                repo.fd = None
    finally:
        repo.thread.release()


__all__ = ["LOCK_NAME", "TIMEOUT", "git_write_lock", "lock_path"]
