"""Where a ``find`` spends its time: per-stage timings, told in one log line (a2kay-6x01.56).

A ``find`` is a handful of worker-thread hops (plan and exact tiers, the head, the rows) around
a query embedding, so a slow one says nothing about *where*. :func:`recording` opens a
:class:`FindStages` for the find; each stage on the way wraps its work in :func:`stage`, and the
find ends with one line on the startup logger (``find: stages ...``), the same voice as the query
embedding's own line. Outside a recording :func:`stage` does nothing, so a caller of the same
code (the CLI's search, a test) pays one context-variable read.

The stages do not overlap, so they sum to the total; what no stage claims is ``other``.
"""

from __future__ import annotations

import contextlib
import contextvars
import logging
import threading
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

#: The stages a find line always carries, in the order they run.
STAGES = ("embed", "fts", "vector", "fuse", "graph", "rerank1", "rerank2", "enrich")
#: The logger the startup (and the query embedding's line) speaks through.
_log = logging.getLogger("a2kay.startup")


class FindStages:
    """Milliseconds (and documents read) per stage of one find, on an injectable clock."""

    def __init__(self, clock: Callable[[], float] = time.perf_counter) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._ms = dict.fromkeys(STAGES, 0.0)
        self._docs = dict.fromkeys(STAGES, 0)
        self._started = clock()

    @contextlib.contextmanager
    def span(self, name: str, docs: int = 0) -> Generator[None]:
        """Charge the time of the block to ``name``; ``docs`` is how many passages it read, when that is a size."""
        began = self._clock()
        try:
            yield
        finally:
            took = (self._clock() - began) * 1000
            with self._lock:
                self._ms[name] += took
                self._docs[name] += docs

    def total_ms(self) -> float:
        """Milliseconds since the find began."""
        return (self._clock() - self._started) * 1000

    def line(self) -> str:
        """``find: stages embed_ms=… … rerank1_docs=… rerank1_ms=… … other_ms=… total_ms=…``, every stage present."""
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
#: A find at least this slow logs its line at INFO; a quicker one logs it at DEBUG.
SLOW_FIND_MS = 1000
#: The clock a recording starts with; a test swaps it for a fake.
CLOCK: Callable[[], float] = time.perf_counter


@contextlib.contextmanager
def recording() -> Generator[FindStages]:
    """Time the find inside the block and log one line when it ends, refused or not.

    Worker threads the find hops to run in a copy of this context, so they see the same recording."""
    stages = FindStages(CLOCK)
    token = _current.set(stages)
    try:
        yield stages
    finally:
        _current.reset(token)
        # One INFO line per query was most of daemon.log (a2kay-x7xr): only a slow find, the one the line exists for, speaks.
        _log.log(logging.INFO if stages.total_ms() >= SLOW_FIND_MS else logging.DEBUG, "%s", stages.line())


def stage(name: str, docs: int = 0) -> contextlib.AbstractContextManager[None]:
    """Charge the block to ``name`` on the find being recorded; nothing when none is."""
    current = _current.get()
    return contextlib.nullcontext() if current is None else current.span(name, docs)
