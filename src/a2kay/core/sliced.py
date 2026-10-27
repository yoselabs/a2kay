"""Whole-vault work done in slices, so the event loop and the write guard are never held for the whole run.

The loop is one thread: a verb that walks twenty thousand files in a plain ``for`` stops every other
request until it ends, guard or no guard. :func:`run_sliced` cuts such a walk into slices of about
``SLICE`` seconds. Between slices it gives the loop back (one ``sleep(0)``), and when given a ``hold``
it takes that lock for the slice only, so a writer queued on the lock gets in before the next slice
(the lock is FIFO). No ``await`` happens inside a slice, which is what makes a slice atomic against
every other task on the loop.

What a slice may rely on is its own: anything read in an earlier slice can have changed since, so a
slice re-reads what it writes (``resync_link_names`` does) or works only from the files themselves.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from contextlib import AbstractAsyncContextManager

#: How long a slice that holds nothing runs before it gives way. A writer's own awaits each wait at most
#: this, plus the item the slice overran with: well under the 5 s bar for an entity write.
SLICE = 0.05
#: The same for a slice that holds the write lock. Longer, because each slice also pays the lock's commit;
#: a writer queued on the lock waits for at most this plus that commit.
HELD_SLICE = 0.25


async def run_sliced[T](
    items: Iterable[T],
    work: Callable[[T], None],
    *,
    hold: Callable[[], AbstractAsyncContextManager[object]] | None = None,
    budget: float | None = None,
) -> None:
    """Call ``work`` on every item, in slices of ``budget`` seconds, entering ``hold()`` around each slice.

    ``items`` may be a lazy iterator; it is advanced inside the slice, so reading the next file is part of
    the slice's time. ``hold`` is the lock the slice's work needs (the write guard or a write scope); a walk
    that only reads passes none. ``budget`` defaults to :data:`HELD_SLICE` with a ``hold``, else :data:`SLICE`.
    An exception from ``work`` leaves the slice and propagates.
    """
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


#: How long a worker thread's pure-Python loop runs before it rests, and how long it rests.
WORK = 0.02
REST = 0.003


class Breather:
    """A worker thread's pure-Python loop gives the GIL back on a schedule: call :meth:`tick` once per item.

    The loop thread and a worker share one GIL, and a worker that parses and chunks files never releases it
    but at the interpreter's 5 ms switch. A request that needs a dozen turns of the GIL (``/healthz``: accept,
    read, write, each a syscall) then waits a dozen switches, and on a loaded machine far more: a rebuild of
    7,676 items left ``/healthz`` unanswered for 119 s (client timeout 0.5 s). After ``work`` seconds of
    running, :meth:`tick` sleeps ``rest``, which frees the GIL outright, so the loop gets a window to finish a
    request. The cost is ``rest / work`` of the worker's time. Only for a thread: ``time.sleep`` on the loop
    would stop it. The clock and the sleep are parameters so a test drives it with neither.
    """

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
