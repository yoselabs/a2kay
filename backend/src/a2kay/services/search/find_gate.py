"""The find gate — background work yields to the finds in flight (ADR 0073 decision 3).

A find waits for the embedder behind whatever batch the background pass has started, and the
model's threads compete with the rerankers for the cores. The pass therefore asks the gate before
each batch: while a find runs, and for a short grace after the last one ends, it waits. A batch
already in flight finishes; only new ones wait. One gate per :class:`~a2kay.services.search.retrieval.Retrieval`,
never a global, and it counts finds on the loop only (no lock).
"""

from __future__ import annotations

import asyncio
import time
from contextlib import contextmanager
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Generator


class FindGate:
    """A count of the finds running, and a way to wait until none has for ``grace`` seconds."""

    def __init__(self, *, clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], Awaitable[object]] = asyncio.sleep) -> None:
        self._clock, self._sleep = clock, sleep
        self._active = 0
        self._ended = float("-inf")
        self._idle = asyncio.Event()
        self._idle.set()

    @property
    def active(self) -> int:
        """How many finds are running now."""
        return self._active

    def idle_for(self) -> float:
        """Seconds since the last find ended; ``0`` while one runs, infinite before the first."""
        return 0.0 if self._active else self._clock() - self._ended

    @contextmanager
    def running(self) -> Generator[None]:
        """Mark one find as running for the length of the ``with`` block."""
        self._active += 1
        self._idle.clear()
        try:
            yield
        finally:
            self._active -= 1
            self._ended = self._clock()
            if not self._active:
                self._idle.set()

    async def quiet(self, grace: float) -> None:
        """Return once no find is running and the last one ended at least ``grace`` seconds ago."""
        while True:
            await self._idle.wait()
            remaining = self._ended + grace - self._clock()
            if remaining <= 0:
                return
            await self._sleep(remaining)


__all__ = ["FindGate"]
