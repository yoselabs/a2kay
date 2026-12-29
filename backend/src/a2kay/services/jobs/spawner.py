from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from a2kay.core.vault.merge_switch import record_merge_on
from a2kay.services.jobs.claimed_run import calls_agent
from a2kay.services.jobs.protocol import SPOKE_TOKEN_ENV, SPOKE_URL_ENV
from a2kay.services.jobs.runner import _child_env, execute_job_subprocess, resolve_trusted_record

if TYPE_CHECKING:
    from collections.abc import Callable, Collection

    from a2kay.core.vault.layout import VaultLayout
    from a2kay.core.writes.leases import LeaseRegistry
    from a2kay.services.jobs.history import JobRunResult
    from a2kay.services.jobs.runner import JobExecutor

_JOB_SCOPES = frozenset({"jobs"})


class JobSpawner:
    def __init__(
        self,
        layout: VaultLayout,
        leases: LeaseRegistry,
        *,
        registered: Callable[[], Collection[str]] | None = None,
        execute: JobExecutor = execute_job_subprocess,
    ) -> None:
        self._layout = layout
        self._leases = leases
        self._registered = registered
        self._execute = execute

    def run(
        self, name: str, *, spoke_url: str, args: dict[str, object] | None = None, env_overrides: dict[str, str] | None = None
    ) -> JobRunResult:
        registered = self._registered() if self._registered is not None else None
        record = resolve_trusted_record(self._layout, name, registered=registered)
        job = record.meta.name if record.meta is not None else record.path.stem
        claims: dict[str, object] = {"run_id": uuid.uuid4().hex[:12]}
        if record_merge_on():
            claims["job_paid"] = calls_agent(record.meta, self._layout.registry_path) if record.meta is not None else True
        token = self._leases.mint(scopes=_JOB_SCOPES, subject=f"job:{job}", claims=claims)
        try:
            env = _child_env(
                self._layout,
                {**(env_overrides or {}), SPOKE_URL_ENV: spoke_url, SPOKE_TOKEN_ENV: token},
            )
            return self._execute(record, name, env, args=args)
        finally:
            self._leases.revoke(token)


__all__ = ["JobSpawner"]
