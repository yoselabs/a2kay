from __future__ import annotations

import asyncio
import secrets
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from types import TracebackType


class WriteGuard:
    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._boot = secrets.token_hex(4)
        self._count = 0

    @property
    def revision(self) -> str:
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
