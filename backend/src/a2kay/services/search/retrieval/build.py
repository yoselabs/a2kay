from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

from async_scope import to_thread_joined

if TYPE_CHECKING:
    from a2kay.core.writes.write_guard import WriteGuard
    from a2kay.services.indexes import IndexSet
    from a2kay.services.search.index import SearchStore


class SearchBuild:
    def __init__(self, search: SearchStore | None, indexes: IndexSet | None) -> None:
        self._search = search
        self._indexes = indexes
        self._build: asyncio.Task[None] | None = None
        self.progress: tuple[int, int] | None = None

    def begin(self, guard: WriteGuard) -> asyncio.Task[None] | None:
        if self._search is None or self._indexes is None:
            return None
        if self._build is None or self._build.done():
            self._build = asyncio.ensure_future(self._run(guard))
            self._build.add_done_callback(self._built)
        return self._build

    async def _run(self, guard: WriteGuard) -> None:
        assert self._search is not None  # noqa: S101
        assert self._indexes is not None  # noqa: S101
        previous = self._search.progress

        def note(done: int, total: int) -> None:
            self.progress = (done, total)
            if previous is not None:
                previous(done, total)

        self._search.progress = note
        try:
            async with guard:
                await to_thread_joined(self._indexes.ensure)
        finally:
            self._search.progress = previous
            self.progress = None

    async def settle(self) -> None:
        if self._build is not None and not self._build.done():
            _ = self._build.cancel()
            _ = await asyncio.wait([self._build])

    @staticmethod
    def _built(task: asyncio.Task[None]) -> None:
        if not task.cancelled() and (exc := task.exception()) is not None:
            logging.getLogger(__name__).error("building the search index failed", exc_info=exc)
