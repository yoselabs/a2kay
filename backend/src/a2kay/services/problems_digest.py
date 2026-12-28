from __future__ import annotations

import asyncio
import logging
import time
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from a2kay.wire.models import CountAt, EmbeddingCoverage, JobStates, ProblemsDigest, SeverityCounts

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping

    from a2kay.wire.models import ValidateVaultReport

log = logging.getLogger(__name__)

MAX_AGE = 60.0


def stamp() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def severity_counts(report: ValidateVaultReport, checked_at: str) -> SeverityCounts:
    held = {"block": 0, "warn": 0, "info": 0}
    for row in report.schema_findings:
        held[row.severity if row.severity in held else "warn"] += 1
    return SeverityCounts(**held, checked_at=checked_at)


def embedding_coverage(coverage: Mapping[str, object], checked_at: str) -> EmbeddingCoverage:

    def number(key: str) -> int:
        value = coverage.get(key, 0)
        return int(value) if isinstance(value, int | float) else 0

    percent = coverage.get("percent", 0)
    return EmbeddingCoverage(
        total=number("total"),
        embedded=number("embedded"),
        pending=number("pending"),
        skipped=number("skipped"),
        percent=float(percent) if isinstance(percent, int | float) else 0.0,
        checked_at=checked_at,
    )


def job_states(last_status: Mapping[str, str | None], checked_at: str) -> JobStates:
    states: dict[str, int] = {}
    for status in last_status.values():
        key = status or "never_run"
        states[key] = states.get(key, 0) + 1
    return JobStates(states=dict(sorted(states.items())), checked_at=checked_at)


def counted(count: int, checked_at: str) -> CountAt:
    return CountAt(count=count, checked_at=checked_at)


class DigestCache:
    def __init__(self, compute: Callable[[], Awaitable[ProblemsDigest]], *, max_age: float = MAX_AGE) -> None:
        self._compute = compute
        self._max_age = max_age
        self._digest: ProblemsDigest | None = None
        self._taken = 0.0
        self._flight: asyncio.Task[ProblemsDigest] | None = None

    async def read(self) -> ProblemsDigest:
        if self._digest is None:
            return await asyncio.shield(self._refresh())
        if time.monotonic() - self._taken >= self._max_age:
            _ = self._refresh()
        return self._digest

    def _refresh(self) -> asyncio.Task[ProblemsDigest]:
        if self._flight is None:
            self._flight = asyncio.ensure_future(self._run())
        return self._flight

    async def _run(self) -> ProblemsDigest:
        try:
            digest = await self._compute()
        except Exception:
            if self._digest is None:
                raise
            log.exception("problems digest: refreshing failed; the last digest is still answered")
            self._taken = time.monotonic()
            return self._digest
        finally:
            self._flight = None
        self._digest, self._taken = digest, time.monotonic()
        return digest
