from __future__ import annotations

import logging
import os
import socket
import sqlite3
import time
from typing import TYPE_CHECKING, Protocol

from any_llm import ProviderName
from any_llm.select import DEFAULT_PROVIDER
from git_porcelain import GitError
from ruamel.yaml import YAML

from a2kay.core.typed_errors import DerivedStoreDamagedError
from a2kay.core.vault.merge_switch import record_merge_on
from a2kay.services.jobs.claims import SyncPointUnreachableError
from a2kay.services.jobs.history import JobRunResult

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable
    from pathlib import Path

    from a2kay.services.jobs.claims import Claim, Claims
    from a2kay.services.jobs.manifest import JobMeta

log = logging.getLogger(__name__)

_NO_SYNC_POINT = frozenset({"off", "untracked", "no_remote"})
_REACHABLE = frozenset({"ok", "pending", "degraded"})
_STALE_MARGIN_SECONDS = 300
_OUTAGE_WAIT_SECONDS = 600


class SyncReport(Protocol):
    @property
    def state(self) -> str: ...

    @property
    def pushed(self) -> bool: ...


def server_name(*, hostname: Callable[[], str] = socket.gethostname) -> str:
    return os.environ.get("A2KAY_SERVER", "").strip() or hostname()


def calls_agent(meta: JobMeta, registry_path: Path) -> bool:
    if "llm" not in meta.needs:
        return False
    provider = meta.llm_provider
    if not provider and registry_path.exists():
        data = YAML(typ="safe").load(registry_path.read_text(encoding="utf-8"))
        block = data.get("llm") if isinstance(data, dict) else None
        provider = str(block.get("provider") or DEFAULT_PROVIDER) if isinstance(block, dict) else None
    return (provider or DEFAULT_PROVIDER) != ProviderName.OPENAI_COMPATIBLE


class ClaimedRun:
    def __init__(
        self,
        *,
        claims: Claims,
        sync: Callable[[], Awaitable[SyncReport]] | None,
        registry_path: Path,
        server: str | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._claims = claims
        self._sync = sync
        self._registry_path = registry_path
        self._server = server if server is not None else server_name()
        self._clock = clock
        self._observed: dict[str, tuple[Claim, float]] = {}
        self._outage_since: float | None = None
        self._waiting: dict[str, str] = {}

    def waiting_reason(self, name: str) -> str | None:
        return self._waiting.get(name) if record_merge_on() else None

    async def _take(self, meta: JobMeta, *, watch: bool) -> Claim:
        claim = await self._claims.take(meta.name, self._server)
        if claim.holder == self._server:
            self._observed.pop(meta.name, None)
            return claim
        if watch or record_merge_on():
            now = self._clock()
            previous = self._observed.get(meta.name)
            if previous is None or previous[0].token != claim.token:
                self._observed[meta.name] = (claim, now)
            elif watch and now - previous[1] >= meta.timeout_seconds + _STALE_MARGIN_SECONDS:
                replacement = await self._claims.take_over(claim, self._server)
                if replacement is not None:
                    self._observed.pop(meta.name, None)
                    return replacement
        return claim

    def _skipped(self, meta: JobMeta, reason: str) -> JobRunResult:
        self._waiting[meta.name] = reason
        return JobRunResult(name=meta.name, status="skipped", duration_ms=0, error=reason)

    async def run(
        self,
        meta: JobMeta,
        run: Callable[[], Awaitable[JobRunResult]],
        *,
        watch: bool = False,
    ) -> JobRunResult:
        if not meta.claim:
            self._waiting.pop(meta.name, None)
            return await run()
        claim = await self._prepare(meta, watch=watch)
        if isinstance(claim, JobRunResult):
            return claim
        self._waiting.pop(meta.name, None)
        try:
            return await run()
        finally:
            if claim is not None:
                await self._publish(claim)

    async def _prepare(self, meta: JobMeta, *, watch: bool) -> Claim | JobRunResult | None:
        claim: Claim | None = None
        try:
            claim = await self._take(meta, watch=watch)
            if claim.holder != self._server:
                self._outage_since = None
                return self._skipped(meta, f"held by server {claim.holder}")
            report = await self._sync_before()
        except SyncPointUnreachableError as exc:
            return await self._unreachable(meta, claim, exc)
        if report is None or report.state in _NO_SYNC_POINT:
            await self._release(claim)
            return None
        return claim

    async def _unreachable(self, meta: JobMeta, claim: Claim | None, error: SyncPointUnreachableError) -> JobRunResult | None:
        if error.outage:
            self._note_outage()
        if claim is not None and claim.holder == self._server:
            await self._release(claim)
        if not calls_agent(meta, self._registry_path):
            return None
        if record_merge_on() and error.outage:
            return self._offline(meta)
        return self._skipped(meta, f"sync point unreachable for server {self._server}: {error}")

    def _note_outage(self) -> None:
        if record_merge_on() and self._outage_since is None:
            self._outage_since = self._clock()

    def _offline(self, meta: JobMeta) -> JobRunResult | None:
        now = self._clock()
        observed = self._observed.get(meta.name)
        if observed is not None and now - observed[1] < meta.timeout_seconds + _STALE_MARGIN_SECONDS:
            return self._skipped(meta, f"held by server {observed[0].holder}")
        if self._outage_since is None or now - self._outage_since < _OUTAGE_WAIT_SECONDS:
            return self._skipped(meta, f"server {self._server} offline; will run locally after 10 minutes")
        return None

    def _observe_sync(self, report: SyncReport | None, outage_since: float | None) -> None:
        if report is None:
            return
        if report.state in _REACHABLE and not record_merge_on():
            self._outage_since = None
        elif report.state == "offline":
            self._outage_since = outage_since
            self._note_outage()

    async def refresh_claims(self) -> None:
        self._outage_since = None
        try:
            claims = await self._claims.list()
        except (GitError, OSError, sqlite3.Error, DerivedStoreDamagedError, SyncPointUnreachableError) as exc:
            if isinstance(exc, SyncPointUnreachableError) and exc.outage:
                self._note_outage()
            log.exception(
                "server %s kept its remembered job claims because refresh was unreachable",
                self._server,
                exc_info=RuntimeError("details withheld"),
            )
            return
        now = self._clock()
        observed: dict[str, tuple[Claim, float]] = {}
        for claim in claims:
            if claim.holder == self._server:
                continue
            previous = self._observed.get(claim.job)
            since = previous[1] if previous is not None and previous[0].token == claim.token else now
            observed[claim.job] = (claim, since)
        self._observed = observed

    async def _sync_before(self) -> SyncReport | None:
        outage_since = self._outage_since
        try:
            report = await self._sync() if self._sync is not None else None
        except (GitError, OSError, sqlite3.Error, DerivedStoreDamagedError) as exc:
            raise SyncPointUnreachableError(str(exc)) from exc
        self._observe_sync(report, outage_since)
        if report is not None and report.state not in _NO_SYNC_POINT and report.state not in _REACHABLE:
            msg = f"sync state {report.state}"
            raise SyncPointUnreachableError(msg, outage=report.state == "offline")
        return report

    async def _publish(self, claim: Claim) -> None:
        outage_since = self._outage_since
        try:
            report = await self._sync() if self._sync is not None else None
            self._observe_sync(report, outage_since)
            if report is not None and report.pushed:
                await self._release(claim)
        except (GitError, OSError, sqlite3.Error, DerivedStoreDamagedError, SyncPointUnreachableError) as exc:
            if isinstance(exc, SyncPointUnreachableError) and exc.outage:
                self._note_outage()
            log.exception(
                "job %s on %s kept its claim after an unconfirmed push", claim.job, self._server, exc_info=RuntimeError("details withheld")
            )

    async def _release(self, claim: Claim) -> None:
        try:
            if not await self._claims.release(claim):
                log.info("job %s on %s has a newer claim; leaving it held", claim.job, self._server)
        except SyncPointUnreachableError:
            log.exception(
                "job %s on %s kept its claim because release was unreachable",
                claim.job,
                self._server,
                exc_info=RuntimeError("details withheld"),
            )
