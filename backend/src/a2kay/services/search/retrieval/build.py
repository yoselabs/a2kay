"""The build of a cold search index: one task shared by whoever asks for the index meanwhile, and how far it is.

Split from :mod:`a2kay.services.search.retrieval`. ``IndexSet`` owns the decision of how an index is built; this owns
that the build runs once, off the event loop, under the write guard, and is stopped before the stores close.
"""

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
    """The build running now, if any, over a search store and the index set that builds it."""

    def __init__(self, search: SearchStore | None, indexes: IndexSet | None) -> None:
        self._search = search
        self._indexes = indexes
        #: The build running now, shared by whoever asks for the index meanwhile; and how far it is.
        self._build: asyncio.Task[None] | None = None
        #: ``(done, total)`` files while a build runs, else ``None``.
        self.progress: tuple[int, int] | None = None

    def begin(self, guard: WriteGuard) -> asyncio.Task[None] | None:
        """The running build, or a new one (on the loop); ``None`` when the index cannot be built here."""
        if self._search is None or self._indexes is None:
            return None
        if self._build is None or self._build.done():
            self._build = asyncio.ensure_future(self._run(guard))
            self._build.add_done_callback(self._built)
        return self._build

    async def _run(self, guard: WriteGuard) -> None:
        assert self._search is not None  # noqa: S101 — `begin` checked
        assert self._indexes is not None  # noqa: S101 — `begin` checked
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
        """The running build, stopped before the stores close (a2kay-6x01.38): cancelled while it waits for the
        write guard, waited for once its thread runs. Python cannot stop a thread, and closing the store under
        one crashes the process. A refused ``find`` and serve's warm stage leave a build no one else awaits."""
        if self._build is not None and not self._build.done():
            _ = self._build.cancel()
            _ = await asyncio.wait([self._build])

    @staticmethod
    def _built(task: asyncio.Task[None]) -> None:
        """A build nobody awaits (a refused ``find`` began it) must not fail unseen; the next ask starts another."""
        if not task.cancelled() and (exc := task.exception()) is not None:
            logging.getLogger(__name__).error("building the search index failed", exc_info=exc)
