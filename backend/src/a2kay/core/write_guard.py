"""WriteGuard — one process-global write lock over the shared store handle.

The internal spoke runs a second listener in the same ``serve`` process, sharing
the one set of store connections with the public MCP/API listener. The
shared handle gives no concurrency safety, so write serialization is a2kay's own
responsibility (ADR-0029's write-serialization caveat).

a2kay's write verbs are ``async def`` over that single connection (which is
"single-threaded by design"), and they ``await`` mid-transaction (file I/O,
index updates). Without a lock, coroutine A can yield between its ``BEGIN`` and
``COMMIT`` and let coroutine B issue a second ``BEGIN`` on the same connection —
one connection holds one transaction, so B's writes would land inside A's.

``WriteGuard`` wraps a single :class:`asyncio.Lock` (correct because verbs are
invoked directly on the event loop — no thread offload). Every ``@write()`` verb wraps
its **whole** mutating critical section (file write + store transaction + index
update) in ``async with guard:``. One acquisition per verb call = one per file,
so a long job that writes N files takes the lock N times briefly and releases
between files, never starving public callers. Reads do not take the guard: a ``find`` reads in
a worker thread (a2kay-6x01.48), and the graph store's own lock keeps a statement, and a
transaction, whole against it, so a read never lands inside another coroutine's transaction.
"""

from __future__ import annotations

import asyncio
import secrets
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from types import TracebackType


class WriteGuard:
    """A process-global async lock guarding the single shared store handle.

    Use as an async context manager around a write's mutating critical section::

        async with guard:
            ...  # file write + store txn + index update

    One instance per ``serve`` process, shared by every router so all writers
    (spoke jobs and public agents alike) serialize through the same lock.
    """

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        # A random token per guard (per process): a restart never reissues a revision an old
        # client still holds in an ETag. The count moves at every release.
        self._boot = secrets.token_hex(4)
        self._count = 0

    @property
    def revision(self) -> str:
        """The vault revision: changes after every write section, reindex slice and index fill.

        Every writer takes this guard, so a release is the one place that cannot miss a change
        (files, graph and search are durable by then). An HTTP layer reads it *before* running
        a read verb and builds its ETag from it: data newer than the label only costs a refetch,
        data older than the label cannot happen. A release moves it even when the body raised,
        because files may already have landed. Not covered: an edit made outside a2kay shows only
        once the fs-watcher applies it (its burst takes the guard), and state that is not the
        vault (audit log, feedback list, health, job status) never goes through here.
        """
        return f"{self._boot}.{self._count}"

    async def __aenter__(self) -> Self:
        await self._lock.acquire()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._count += 1
        self._lock.release()
