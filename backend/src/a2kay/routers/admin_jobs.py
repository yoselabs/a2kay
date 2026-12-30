from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import verbs

from a2kay.core.calls.call_context import CLI_PRINCIPAL, current_call
from a2kay.core.typed_errors import InvalidArgumentError, JobInvalidError
from a2kay.routers import _base as verb
from a2kay.services.audit.middleware import audited
from a2kay.services.jobs import run_job as run_job_svc
from a2kay.services.jobs.history import RunHistoryStore
from a2kay.services.jobs.manifest import discover_all as discover_jobs
from a2kay.services.jobs.manifest import missing_kinds
from a2kay.services.jobs.protocol import MAX_MODEL_CALLS_ENV
from a2kay.services.jobs.runner import execute_job_subprocess, resolve_trusted_record
from a2kay.services.jobs.spawner import JobSpawner
from a2kay.services.jobs.trust import TrustStore
from a2kay.wire.models import JobRunReport, JobStatusReport, JobSummary, TrustResult

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from contextlib import AbstractAsyncContextManager

    from a2kay.core.vault.layout import VaultLayout
    from a2kay.core.writes.leases import LeaseRegistry
    from a2kay.services.jobs.claimed_run import ClaimedRun
    from a2kay.services.jobs.history import JobRunResult
    from a2kay.services.jobs.runner import JobExecutor
    from a2kay.services.ontology_store import OntologyStore

_CLI: tuple[verb.Surface, ...] = ("cli",)
_CLI_API: tuple[verb.Surface, ...] = ("cli", "api")


class AdminJobs(verb.Router):
    _layout: VaultLayout
    _ontology: OntologyStore
    _leases: LeaseRegistry | None
    job_spoke: Callable[[], AbstractAsyncContextManager[str]] | None

    def __init__(self, *, job_flow: ClaimedRun, job_execute: JobExecutor = execute_job_subprocess) -> None:
        super().__init__()
        self.job_flow = job_flow
        self._job_execute = job_execute

    @verb.read(name="admin_list_jobs", cache=False, surfaces=_CLI_API)
    @audited("admin.list_jobs")
    async def list_jobs(self) -> list[JobSummary]:
        """List jobs in `.a2kay/jobs/` (metadata via AST — never executes them)."""
        out: list[JobSummary] = []
        call = current_call()
        owner = verbs.surface() != "api" and (call is None or call.principal == CLI_PRINCIPAL)
        for rec in discover_jobs(self._layout.jobs_dir):
            m = rec.meta
            reason = rec.reason
            if reason and not owner:
                reason = "job_invalid; the owner should inspect the local job definition"
            out.append(
                JobSummary(
                    name=m.name if m else rec.path.stem,
                    valid=rec.valid,
                    reason=reason,
                    schedule=m.schedule if m else None,
                    triggers=list(m.triggers) if m else [],
                    needs=list(m.needs) if m else [],
                    missing_kinds=list(missing_kinds(m, self._ontology.names())) if m else [],
                    llm_model=m.llm_model if m else None,
                    llm_provider=m.llm_provider if m else None,
                    timeout_seconds=m.timeout_seconds if m else 300,
                )
            )
        return out

    @verb.write(name="admin_run_job", surfaces=_CLI, destructive=True, idempotent=True)
    @audited("admin.run_job")
    async def run_job(self, *, name: str, args: dict[str, object] | None = None, max_model_calls: int | None = None) -> JobRunReport:
        """Run a trusted job by name (refused if the vault is untrusted).

        ``args`` is an optional JSON object handed to the job over stdin (a job
        must declare ``run(ctx, args)`` to receive it); it is validated + size-
        capped by the service before the subprocess is spawned. CLI-only (D-4).
        ``max_model_calls`` lets this one run make up to that many model calls whatever
        the day's ceiling; each is still charged to the day (ADR 0078).
        """
        if max_model_calls is not None and (isinstance(max_model_calls, bool) or max_model_calls < 1):
            msg = "max_model_calls must be a positive integer"
            raise InvalidArgumentError(msg, hint="pass --max-model-calls N with N of 1 or more", details={"argument": "max_model_calls"})
        env = {MAX_MODEL_CALLS_ENV: str(max_model_calls)} if max_model_calls is not None else None
        registered = self._ontology.names()

        async def run() -> JobRunResult:
            if self.job_spoke is None or self._leases is None:
                return run_job_svc(self._layout, name, args=args, env_overrides=env, registered=registered, execute=self._job_execute)
            return await self._run_job_looped_back(self.job_spoke, self._leases, name, args=args, env=env, registered=registered)

        record = resolve_trusted_record(self._layout, name, registered=registered)
        if record.meta is None:
            msg = f"job invalid: {record.reason}"
            raise JobInvalidError(msg, details={"job": name, "check": "job_metadata_invalid"})
        r = await self.job_flow.run(record.meta, run)
        return JobRunReport(name=r.name, status=r.status, duration_ms=r.duration_ms, result=r.result, error=r.error)

    async def _run_job_looped_back(
        self,
        job_spoke: Callable[[], AbstractAsyncContextManager[str]],
        leases: LeaseRegistry,
        name: str,
        *,
        args: dict[str, object] | None,
        env: dict[str, str] | None,
        registered: Sequence[str],
    ) -> JobRunResult:
        resolve_trusted_record(self._layout, name, registered=registered)
        spawner = JobSpawner(self._layout, leases, registered=lambda: registered, execute=self._job_execute)
        async with job_spoke() as url:
            started = datetime.now(UTC)
            r = await asyncio.to_thread(spawner.run, name, spoke_url=url, args=args, env_overrides=env)
            finished = datetime.now(UTC)
        with RunHistoryStore.open(self._layout.runs_db) as history:
            history.record(r, started_at=started, finished_at=finished, full_run=not (args and args.get("node_uris")))
        return r

    @verb.read(name="admin_job_status", cache=False, surfaces=_CLI_API)
    @audited("admin.job_status")
    async def job_status(self, *, name: str) -> JobStatusReport:
        """Report the last run of the job `name` and its current in-memory waiting reason.

        ``found`` says whether a run was recorded; ``waiting_reason`` also appears before the first run
        and clears when the next execution starts.
        """
        waiting_reason = self.job_flow.waiting_reason(name)
        call = current_call()
        owner = verbs.surface() != "api" and (call is None or call.principal == CLI_PRINCIPAL)
        if waiting_reason and not owner:
            waiting_reason = "job is waiting; the owner should inspect its local job status"
        with RunHistoryStore.open(self._layout.runs_db) as history:
            row = history.last(name)
            wire_errors = history.wire_errors(name) if owner else []
        if row is None:
            return JobStatusReport(
                name=name,
                found=False,
                waiting_reason=waiting_reason,
                result={"wire_errors": wire_errors} if wire_errors else None,
            )
        result = row.result if owner else None
        if wire_errors:
            result = {**(result if isinstance(result, dict) else {"result": result}), "wire_errors": wire_errors}
        return JobStatusReport(
            name=row.name,
            found=True,
            status=row.status,
            duration_ms=row.duration_ms,
            result=result,
            error=row.error if owner else ("job failed; the owner should inspect its local job status" if row.error else None),
            waiting_reason=waiting_reason,
        )

    @verb.write(name="admin_trust_vault", surfaces=_CLI, destructive=True, idempotent=True)
    @audited("admin.trust_vault")
    async def trust_vault(self) -> TrustResult:
        """Trust this vault's jobs on this machine (recorded outside the vault)."""
        store = TrustStore(self._layout.trust_path)
        store.grant(self._layout.vault_root, self._layout.jobs_dir)
        return TrustResult(vault=str(self._layout.vault_root), trusted=True)

    @verb.write(name="admin_untrust_vault", surfaces=_CLI, destructive=True, idempotent=True)
    @audited("admin.untrust_vault")
    async def untrust_vault(self) -> TrustResult:
        """Stop trusting this vault's jobs on this machine; scheduled jobs are refused until trusted again."""
        store = TrustStore(self._layout.trust_path)
        store.revoke(self._layout.vault_root)
        return TrustResult(vault=str(self._layout.vault_root), trusted=False)
