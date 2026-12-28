from __future__ import annotations

import asyncio
import contextlib
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from contextlib import AbstractAsyncContextManager

SLICE = 0.05
HELD_SLICE = 0.25


async def run_sliced[T](
    items: Iterable[T],
    work: Callable[[T], None],
    *,
    hold: Callable[[], AbstractAsyncContextManager[object]] | None = None,
    budget: float | None = None,
) -> None:
    it = iter(items)
    budget = (SLICE if hold is None else HELD_SLICE) if budget is None else budget
    while True:
        async with hold() if hold is not None else contextlib.nullcontext():
            deadline = time.monotonic() + budget
            for item in it:
                work(item)
                if time.monotonic() >= deadline:
                    break
            else:
                return
        await asyncio.sleep(0)


WORK = 0.02
REST = 0.003


class Breather:
    def __init__(
        self,
        work: float = WORK,
        rest: float = REST,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._work, self._rest, self._clock, self._sleep = work, rest, clock, sleep
        self._since = clock()

    def tick(self) -> None:
        if self._clock() - self._since >= self._work:
            self._sleep(self._rest)
            self._since = self._clock()


__all__ = ["HELD_SLICE", "REST", "SLICE", "WORK", "Breather", "run_sliced"]
