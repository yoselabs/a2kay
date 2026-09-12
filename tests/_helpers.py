"""Helpers importable from every test module.

Separate from `conftest.py` because these are plain functions, not fixtures —
`tests` is a package, so `from tests._helpers import run` resolves from any
subdirectory.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any, TypeVar

if TYPE_CHECKING:
    from collections.abc import Coroutine

T = TypeVar("T")


def run(coro: Coroutine[Any, Any, T]) -> T:
    """Drive one coroutine to completion on a fresh event loop.

    a2kay's verbs are `async def` and the suite drives them with `asyncio.run`
    rather than pytest-asyncio (AGENTS.md §2). This existed as 28 byte-identical
    private copies before it existed once.

    Typed over `Coroutine`, not `Awaitable`: `asyncio.run` accepts only a
    coroutine, so the looser annotation would type-check calls that fail at
    runtime.
    """
    return asyncio.run(coro)
