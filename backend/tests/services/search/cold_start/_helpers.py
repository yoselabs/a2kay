from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from tests._helpers import run
from tests.services.search._warm_support import poll

if TYPE_CHECKING:
    from collections.abc import Callable, Coroutine

    import pytest

    from a2kay.app import Components
    from a2kay.services.search.index import SearchStore


def _create(c: Components, id_: str, body: str) -> None:
    run(c.entity_router.create(type_="project", id_=id_, title=f"P{id_}", body=body))


def _count(store: SearchStore, sql: str, params: list[object] | None = None) -> int:
    row = store._conn.execute(sql, params or []).fetchone()
    assert row is not None
    return int(row[0])


def _counting(monkeypatch: pytest.MonkeyPatch, cls: type, name: str) -> list[int]:
    calls: list[int] = []
    original = getattr(cls, name)

    def wrapper(self: object, *args: object, **kwargs: object) -> object:
        calls.append(1)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(cls, name, wrapper)
    return calls


def _drive_until(service: Callable[[object], Coroutine[object, object, None]], done: Callable[[], bool]) -> None:
    async def _drive() -> None:
        task = asyncio.create_task(service(None))
        try:
            await poll(done)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    run(_drive())
