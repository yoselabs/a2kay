"""Run blocking work in a thread, and never leave that thread running behind a cancel.

``asyncio.to_thread`` returns ``CancelledError`` the moment its task is cancelled, but the
thread keeps going: Python cannot stop one. Whatever the caller did next — release the
write guard, close the store the thread is writing through (Invariant D) — then races
work it believes is finished. :func:`to_thread_joined` waits for the thread before the
cancellation propagates. The cost is plain: a cancel takes as long as the work does.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import TYPE_CHECKING, TypeVar

if TYPE_CHECKING:
    from collections.abc import Callable

_T = TypeVar("_T")


async def to_thread_joined(fn: Callable[[], _T]) -> _T:
    """``await asyncio.to_thread(fn)``, except a cancel first waits for ``fn`` to return."""
    work = asyncio.ensure_future(asyncio.to_thread(fn))
    try:
        return await asyncio.shield(work)
    except asyncio.CancelledError:
        with contextlib.suppress(BaseException):
            await work
        raise


__all__ = ["to_thread_joined"]
