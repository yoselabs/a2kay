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
TIMEOUT = 60.0
_POLL = 0.05


@dataclass
class _Repo:
    thread: threading.RLock = field(default_factory=threading.RLock)
    depth: int = 0
    fd: int | None = None


_REPOS: dict[Path, _Repo] = {}
_REPOS_GUARD = threading.Lock()


_REMOTE_LOCKS: dict[Path, threading.Lock] = {}


def remote_lock(vault: Path) -> threading.Lock:
    with _REPOS_GUARD:
        return _REMOTE_LOCKS.setdefault(vault.resolve(), threading.Lock())


def lock_path(vault: Path) -> Path | None:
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
                os.close(repo.fd)
                repo.fd = None
    finally:
        repo.thread.release()


__all__ = ["LOCK_NAME", "TIMEOUT", "git_write_lock", "lock_path", "remote_lock"]
