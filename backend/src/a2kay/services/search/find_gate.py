from __future__ import annotations

import asyncio
import time
from contextlib import contextmanager
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Generator


class FindGate:
    def __init__(self, *, clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], Awaitable[object]] = asyncio.sleep) -> None:
        self._clock, self._sleep = clock, sleep
        self._active = 0
        self._ended = float("-inf")
        self._idle = asyncio.Event()
        self._idle.set()

    @property
    def active(self) -> int:
        return self._active

    def idle_for(self) -> float:
        return 0.0 if self._active else self._clock() - self._ended

    @contextmanager
    def running(self) -> Generator[None]:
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
        while True:
            await self._idle.wait()
            remaining = self._ended + grace - self._clock()
            if remaining <= 0:
                return
            await self._sleep(remaining)


__all__ = ["FindGate"]
