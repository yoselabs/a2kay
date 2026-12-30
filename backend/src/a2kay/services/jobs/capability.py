from __future__ import annotations

from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import TYPE_CHECKING

from a2kay.core.typed_errors import NoProviderError
from a2kay.services.llm import select_provider

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

PROBE_TTL = timedelta(minutes=3)


class JobCapability:
    def __init__(self, registry: Path, *, now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self._registry, self._now = registry, now
        self._probes: dict[str | None, tuple[datetime, str | None]] = {}
        self._lock = Lock()

    def refusal(self, provider: str | None) -> str | None:
        with self._lock:
            now = self._now()
            cached = self._probes.get(provider)
            if cached is not None and now < cached[0] + PROBE_TTL:
                return cached[1]
            try:
                adapter = select_provider(self._registry, provider, require_login=True)
                reason = None if adapter.available() else f"{adapter.name} is not usable on this server"
            except NoProviderError as exc:
                reason = f"{exc}; {exc.hint}" if exc.hint else str(exc)
            self._probes[provider] = now, reason
            return reason
