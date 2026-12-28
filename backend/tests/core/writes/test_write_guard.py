"""WriteGuard — serializes writes at the single shared DuckDB store handle.

The spoke and the public listener share one ``SINGLETON`` connection
(single-threaded by design). Write verbs are ``async def`` and may ``await``
mid-transaction, so without a guard a second coroutine could issue a nested
``BEGIN`` on the same connection. The guard makes the mutating critical section
mutually exclusive (``job-spoke``: "writes are serialized at the single shared
store handle").
"""

from __future__ import annotations

import asyncio

from a2kay.core.writes.write_guard import WriteGuard


def test_concurrent_writers_do_not_interleave() -> None:
    """A connection that forbids nested BEGIN stays consistent under the guard."""

    async def scenario() -> bool:
        guard = WriteGuard()
        in_txn = False
        interleaved = False

        async def write(_n: int) -> None:
            nonlocal in_txn, interleaved
            async with guard:
                # Simulate BEGIN ... <await> ... COMMIT on the one connection.
                if in_txn:
                    interleaved = True  # a 2nd BEGIN while one is open → corruption
                in_txn = True
                await asyncio.sleep(0)  # yield: another coroutine runs here if unguarded
                in_txn = False

        await asyncio.gather(*(write(i) for i in range(20)))
        return interleaved

    assert asyncio.run(scenario()) is False


def test_reads_do_not_take_the_guard() -> None:
    """Reads stay lock-free: a held write guard never blocks a read path."""

    async def scenario() -> bool:
        guard = WriteGuard()
        read_ran = False

        async def long_write() -> None:
            async with guard:
                await asyncio.sleep(0.05)

        async def read() -> None:
            nonlocal read_ran
            read_ran = True  # no `async with guard` — must not wait on the writer

        writer = asyncio.create_task(long_write())
        await asyncio.sleep(0)  # let the writer take the lock
        await read()
        await writer
        return read_ran

    assert asyncio.run(scenario()) is True


def test_guard_released_between_sequential_acquisitions() -> None:
    """Per-file acquisition: a long job re-takes the guard briefly per unit."""

    async def scenario() -> list[str]:
        guard = WriteGuard()
        order: list[str] = []

        async def unit(tag: str) -> None:
            async with guard:
                order.append(f"start:{tag}")
                await asyncio.sleep(0)
                order.append(f"end:{tag}")

        for i in range(3):
            await unit(str(i))
        return order

    assert asyncio.run(scenario()) == [
        "start:0",
        "end:0",
        "start:1",
        "end:1",
        "start:2",
        "end:2",
    ]


def test_every_release_bumps_the_revision_and_a_reader_sees_it_change() -> None:
    """The revision is what an HTTP ETag is built from: any write section moves it, a read does not."""

    async def scenario() -> tuple[str, str, str]:
        guard = WriteGuard()
        before = guard.revision
        assert guard.revision == before  # reading is free and stable
        async with guard:
            during = guard.revision
        return before, during, guard.revision

    before, during, after = asyncio.run(scenario())
    assert during == before  # the bump is at release: a read inside the write still carries the old label
    assert after != before


def test_a_failed_write_still_bumps_the_revision() -> None:
    """Files may have landed before the body raised, so a failure moves the revision too."""

    async def scenario() -> tuple[str, str]:
        guard = WriteGuard()
        before = guard.revision
        try:
            async with guard:
                msg = "boom"
                raise RuntimeError(msg)
        except RuntimeError:
            pass
        return before, guard.revision

    before, after = asyncio.run(scenario())
    assert before != after


def test_two_guards_never_share_a_revision() -> None:
    """A restart builds a new guard: its first revision must not collide with the old process's (a client holds old ETags)."""
    assert WriteGuard().revision != WriteGuard().revision
