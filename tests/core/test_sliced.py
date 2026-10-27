"""``run_sliced``: whole-vault work cut into slices that give the loop and the write lock back between them."""

from __future__ import annotations

import asyncio
import contextlib
from typing import TYPE_CHECKING

from a2kay.core.sliced import Breather, run_sliced
from tests._helpers import run

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator


def test_every_item_is_worked_and_other_tasks_run_between_slices() -> None:
    order: list[str] = []

    async def other() -> None:
        order.append("other")

    async def main() -> None:
        task = asyncio.create_task(other())
        # A zero budget makes every item its own slice.
        await run_sliced(range(3), lambda i: order.append(f"work{i}"), budget=0)
        await task

    run(main())

    assert order[:2] == ["work0", "other"]  # the other task ran before the second item
    assert [o for o in order if o != "other"] == ["work0", "work1", "work2"]


def test_the_lock_is_held_for_a_slice_only_and_a_waiter_gets_it_between_slices() -> None:
    lock = asyncio.Lock()
    order: list[str] = []

    @contextlib.asynccontextmanager
    async def hold() -> AsyncGenerator[None]:
        async with lock:
            order.append("enter")
            yield
            order.append("exit")

    async def writer() -> None:
        async with lock:
            order.append("writer")

    async def main() -> None:
        started: list[asyncio.Task[None]] = []

        def work(i: int) -> None:
            order.append(f"work{i}")
            if i == 0:  # a writer arrives while the first slice holds the lock
                started.append(asyncio.create_task(writer()))

        await run_sliced(range(3), work, hold=hold, budget=0)
        await started[0]

    run(main())

    assert order.index("writer") < order.index("work1")  # in after the first slice, not after the whole run
    assert order.count("enter") == order.count("exit")
    assert not lock.locked()


def test_an_item_that_raises_leaves_the_slice_and_releases_the_lock() -> None:
    lock = asyncio.Lock()

    def work(i: int) -> None:
        if i == 1:
            raise ValueError(i)

    async def main() -> None:
        with contextlib.suppress(ValueError):
            await run_sliced(range(3), work, hold=lambda: lock)

    run(main())

    assert not lock.locked()


def test_nothing_to_do_still_returns() -> None:
    run(run_sliced([], lambda _: None))


def test_a_breather_rests_after_its_work_time_and_not_before() -> None:
    now = [0.0]
    rests: list[float] = []

    def rest(seconds: float) -> None:
        rests.append(seconds)
        now[0] += seconds

    breather = Breather(work=1.0, rest=0.25, clock=lambda: now[0], sleep=rest)
    for _ in range(5):  # each item costs 0.4 s of work
        now[0] += 0.4
        breather.tick()

    assert rests == [0.25]  # after the third item (1.2 s of work); the next two total 0.8 s, short of another
