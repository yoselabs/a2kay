from __future__ import annotations

import asyncio

from a2kay.core.writes.write_guard import WriteGuard


def test_concurrent_writers_do_not_interleave() -> None:

    async def scenario() -> bool:
        guard = WriteGuard()
        in_txn = False
        interleaved = False

        async def write(_n: int) -> None:
            nonlocal in_txn, interleaved
            async with guard:
                if in_txn:
                    interleaved = True
                in_txn = True
                await asyncio.sleep(0)
                in_txn = False

        await asyncio.gather(*(write(i) for i in range(20)))
        return interleaved

    assert asyncio.run(scenario()) is False


def test_reads_do_not_take_the_guard() -> None:

    async def scenario() -> bool:
        guard = WriteGuard()
        read_ran = False

        async def long_write() -> None:
            async with guard:
                await asyncio.sleep(0.05)

        async def read() -> None:
            nonlocal read_ran
            read_ran = True

        writer = asyncio.create_task(long_write())
        await asyncio.sleep(0)
        await read()
        await writer
        return read_ran

    assert asyncio.run(scenario()) is True


def test_guard_released_between_sequential_acquisitions() -> None:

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

    async def scenario() -> tuple[str, str, str]:
        guard = WriteGuard()
        before = guard.revision
        assert guard.revision == before
        async with guard:
            during = guard.revision
        return before, during, guard.revision

    before, during, after = asyncio.run(scenario())
    assert during == before
    assert after != before


def test_a_failed_write_still_bumps_the_revision() -> None:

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
    assert WriteGuard().revision != WriteGuard().revision
