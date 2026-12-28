from __future__ import annotations

import contextlib
import contextvars
import logging
import threading
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

STAGES = ("embed", "fts", "vector", "fuse", "graph", "rerank1", "rerank2", "enrich")
_log = logging.getLogger("a2kay.startup")


class FindStages:
    def __init__(self, clock: Callable[[], float] = time.perf_counter) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._ms = dict.fromkeys(STAGES, 0.0)
        self._docs = dict.fromkeys(STAGES, 0)
        self._started = clock()

    @contextlib.contextmanager
    def span(self, name: str, docs: int = 0) -> Generator[None]:
        began = self._clock()
        try:
            yield
        finally:
            took = (self._clock() - began) * 1000
            with self._lock:
                self._ms[name] += took
                self._docs[name] += docs

    def total_ms(self) -> float:
        return (self._clock() - self._started) * 1000

    def line(self) -> str:
        total = (self._clock() - self._started) * 1000
        with self._lock:
            parts = []
            for name in STAGES:
                if name.startswith("rerank"):
                    parts.append(f"{name}_docs={self._docs[name]}")
                parts.append(f"{name}_ms={round(self._ms[name])}")
            other = max(0.0, total - sum(self._ms.values()))
        return f"find: stages {' '.join(parts)} other_ms={round(other)} total_ms={round(total)}"


_current: contextvars.ContextVar[FindStages | None] = contextvars.ContextVar("find_stages", default=None)
SLOW_FIND_MS = 1000
CLOCK: Callable[[], float] = time.perf_counter


@contextlib.contextmanager
def recording() -> Generator[FindStages]:
    stages = FindStages(CLOCK)
    token = _current.set(stages)
    try:
        yield stages
    finally:
        _current.reset(token)
        _log.log(logging.INFO if stages.total_ms() >= SLOW_FIND_MS else logging.DEBUG, "%s", stages.line())


def stage(name: str, docs: int = 0) -> contextlib.AbstractContextManager[None]:
    current = _current.get()
    return contextlib.nullcontext() if current is None else current.span(name, docs)
