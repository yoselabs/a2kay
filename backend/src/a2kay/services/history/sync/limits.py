from __future__ import annotations

import time
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING

import git_porcelain as git

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Mapping
    from pathlib import Path


MERGE_SECONDS = 300.0
GIT_SECONDS = 60.0
_DEADLINE: ContextVar[tuple[float, Callable[[], float]] | None] = ContextVar("record_merge_deadline", default=None)


@contextmanager
def bounded(clock: Callable[[], float] = time.monotonic) -> Generator[None, None, None]:
    if _DEADLINE.get() is not None:
        yield
        return
    token = _DEADLINE.set((clock() + MERGE_SECONDS, clock))
    try:
        yield
    finally:
        _DEADLINE.reset(token)


def remaining(operation: str) -> float:
    deadline = _DEADLINE.get()
    seconds = GIT_SECONDS if deadline is None else deadline[0] - deadline[1]()
    if seconds <= 0:
        msg = f"record merge timed out during {operation} ({MERGE_SECONDS:g}s limit); retry syncing"
        raise TimeoutError(msg)
    return min(GIT_SECONDS, seconds)


def reader(vault: Path, ambient: Mapping[str, str]) -> git.RealRepo:
    return git.RealRepo(vault, ambient=ambient, read_timeout=remaining("reading merge trees"))
