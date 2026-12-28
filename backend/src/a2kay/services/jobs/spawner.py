"""In-serve job spawner — runs a loopback job under a minted lease (a2kay-job-loopback).

Where ``run_job`` (the CLI / standalone path) spawns a job that opens its own
stores in-process, the ``JobSpawner`` runs *inside* the live ``serve`` process:
it mints a lease on the serve-process ``LeaseRegistry``, hands the spoke URL +
lease token to the subprocess via the environment, and the job loops its
reads/writes back through the one single-writer core (no second DB open, no lock
conflict). The lease is **revoked on exit** — success, failure, or timeout — so
no live token outlives the run.

This is the kernel a future scheduler drives; it adds no autonomous trigger. The
spoke URL is a ``run(...)`` parameter rather than baked in, because it is a
serve-time value (the internal server's loopback address) the scheduler owns and
passes through.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from a2kay.services.jobs.protocol import SPOKE_TOKEN_ENV, SPOKE_URL_ENV
from a2kay.services.jobs.runner import _child_env, execute_job_subprocess, resolve_trusted_record

if TYPE_CHECKING:
    from collections.abc import Callable, Collection

    from a2kay.core.vault.layout import VaultLayout
    from a2kay.core.writes.leases import LeaseRegistry
    from a2kay.services.jobs.history import JobRunResult

# Least-privilege scope for a job's lease (jobs reach entity/graph verbs, never
# operator/admin ones — those are CLI-only and not on the spoke).
_JOB_SCOPES = frozenset({"jobs"})


class JobSpawner:
    """Spawns trusted jobs as loopback subprocesses under a per-run lease."""

    def __init__(self, layout: VaultLayout, leases: LeaseRegistry, *, registered: Callable[[], Collection[str]] | None = None) -> None:
        self._layout = layout
        self._leases = leases
        self._registered = registered

    def run(
        self, name: str, *, spoke_url: str, args: dict[str, object] | None = None, env_overrides: dict[str, str] | None = None
    ) -> JobRunResult:
        """Run job ``name`` looped back over the spoke at ``spoke_url``.

        Refuses untrusted vaults before minting or spawning. Optional ``args`` are
        threaded to the child identically to ``run_job`` (validated + piped over
        stdin by ``execute_job_subprocess``). The lease is minted before the
        subprocess starts and revoked in ``finally``, so it never outlives the run
        regardless of outcome.
        """
        registered = self._registered() if self._registered is not None else None
        record = resolve_trusted_record(self._layout, name, registered=registered)
        # One run id per spawn: its history commits carry it (A2kay-Job-Run), so a bad
        # run can be found and reverted as a unit.
        token = self._leases.mint(scopes=_JOB_SCOPES, subject=f"job:{name}", claims={"run_id": uuid.uuid4().hex[:12]})
        try:
            env = _child_env(
                self._layout,
                {**(env_overrides or {}), SPOKE_URL_ENV: spoke_url, SPOKE_TOKEN_ENV: token},
            )
            return execute_job_subprocess(record, name, env, args=args)
        finally:
            self._leases.revoke(token)


__all__ = ["JobSpawner"]
