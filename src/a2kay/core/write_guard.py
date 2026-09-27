"""WriteGuard — one process-global write lock over the shared store handle.

The internal spoke runs a second listener in the same ``serve`` process, sharing
the one ``SINGLETON`` DuckDB connection with the public MCP/API listener. The
shared handle gives no concurrency safety, so write serialization is a2kay's own
responsibility (ADR-0029's write-serialization caveat).

a2kay's write verbs are ``async def`` over that single connection (which is
"single-threaded by design"), and they ``await`` mid-transaction (file I/O,
index updates). Without a lock, coroutine A can yield between its ``BEGIN`` and
``COMMIT`` and let coroutine B issue a second ``BEGIN`` on the same connection —
DuckDB does not support concurrent transactions on one connection, so the store
corrupts.

``WriteGuard`` wraps a single :class:`asyncio.Lock` (correct because verbs are
invoked directly on the event loop — no thread offload). Every ``@write()`` verb wraps
its **whole** mutating critical section (file write + store transaction + index
update) in ``async with guard:``. One acquisition per verb call = one per file,
so a long job that writes N files takes the lock N times briefly and releases
between files, never starving public callers. Reads do not take the guard: each
is a single synchronous store call with no ``await`` inside, so it runs
atomically on the loop and cannot land inside another coroutine's transaction.
"""

from __future__ import annotations

import asyncio
import functools
from typing import TYPE_CHECKING, Any, ParamSpec, Self, TypeVar

if TYPE_CHECKING:
    from collections.abc import Callable, Coroutine
    from types import TracebackType

_P = ParamSpec("_P")
_R = TypeVar("_R")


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

    async def __aenter__(self) -> Self:
        await self._lock.acquire()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._lock.release()


def serialized_write(func: Callable[_P, Coroutine[Any, Any, _R]]) -> Callable[_P, Coroutine[Any, Any, _R]]:
    """Wrap a write verb so its whole body runs under the router's ``WriteGuard``.

    Applied as the **innermost** decorator (directly above ``async def``, below
    ``@audited``) so the entire mutating critical section — including the
    read-check-write of the ``if_version`` precondition — is mutually exclusive
    on the shared store handle. Signature-preserving (``functools.wraps`` →
    ``__wrapped__``) so verb derivation still introspects the verb's real
    keyword-only parameters.

    The decorated method's ``self`` MUST carry a ``_write_guard`` attribute.

    Typed over ``Coroutine``, not ``Awaitable``. The wrapper is an ``async def``, so a
    coroutine is what it really returns, and the looser annotation was lossy in the one
    direction that matters: ``asyncio.run`` accepts only a coroutine, so every caller
    driving a decorated verb — the whole test suite, and ``jobsdk.ctx`` — had to cast the
    truth back in.
    """

    @functools.wraps(func)
    async def wrapper(*args: _P.args, **kwargs: _P.kwargs) -> _R:
        self: Any = args[0]
        async with self._write_guard:
            return await func(*args, **kwargs)

    return wrapper
