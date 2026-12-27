"""The Problems digest verb of :class:`~a2kay.routers.admin.AdminRouter`: counts for the owner's web UI, cached (a2kay-lsdg.16)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from async_scope import to_thread_joined

from a2kay.routers import _base as verb
from a2kay.services.audit.middleware import audited
from a2kay.services.jobs.history import RunHistoryStore
from a2kay.services.jobs.manifest import discover_all as discover_jobs
from a2kay.services.problems_digest import (
    DigestCache,
    counted,
    embedding_coverage,
    job_states,
    severity_counts,
    stamp,
)
from a2kay.services.search import warm
from a2kay.wire.models import ProblemsDigest

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from a2kay.core.vault.layout import VaultLayout
    from a2kay.services.graph.store import GraphStore
    from a2kay.wire.models import ValidateVaultReport

#: The owner's web UI reads the digest from the internal `api` surface, and the operator from the CLI like the other state
#: reads; never MCP (an agent counts problems with `find`).
_CLI_API: tuple[verb.Surface, ...] = ("cli", "api")


class AdminProblems(verb.Router):
    """The digest of the vault's problems: counts, each with when it was taken."""

    # Set by AdminRouter.__init__ (declared here for the mixin's type checks).
    _layout: VaultLayout
    _graph: GraphStore
    #: The doctor's whole report, set by `app` (the graph router owns the checks); unset, the digest cannot be computed.
    doctor_report: Callable[[], Awaitable[ValidateVaultReport]] | None = None
    _digest: DigestCache | None = None

    @verb.read(name="admin_problems", cache=False, surfaces=_CLI_API)
    @audited("admin.problems")
    async def problems(self) -> ProblemsDigest:
        """The vault's problems as counts, each with the instant it was taken (`checked_at`): findings by severity (block,
        warn, info), broken refs, jobs by the state of their last run, the projection queue and the embedding coverage.
        The answer is the last digest, at most a minute old, refreshed in the background; the first call after a start waits
        for the first one. The lists behind the counts are `graph_doctor` and `graph_validate_vault`. Not on MCP.
        """
        if self._digest is None:
            self._digest = DigestCache(self._compute_digest)
        return await self._digest.read()

    async def _compute_digest(self) -> ProblemsDigest:
        doctor = self.doctor_report
        if doctor is None:
            msg = "the problems digest needs the doctor wired in (a2kay.app.build_components does)"
            raise RuntimeError(msg)
        report = await doctor()
        checked = stamp()
        findings, broken = severity_counts(report, checked), counted(len(report.broken_refs), checked)
        states = await to_thread_joined(self._last_runs)
        jobs = job_states(states, stamp())
        pending = counted(len(await to_thread_joined(self._graph.pending)), stamp())
        coverage = warm.status(warm.rerank_models())["coverage"]
        embedding = embedding_coverage(coverage if isinstance(coverage, dict) else {}, stamp())
        return ProblemsDigest(findings=findings, broken_refs=broken, jobs=jobs, pending=pending, embedding=embedding)

    def _last_runs(self) -> dict[str, str | None]:
        """Each job in the jobs folder with its last run's status: `None` for a job never run, `invalid` for a file that is no job."""
        found = discover_jobs(self._layout.jobs_dir)
        with RunHistoryStore.open(self._layout.runs_db) as history:
            out: dict[str, str | None] = {}
            for record in found:
                name = record.meta.name if record.meta else record.path.stem
                last = history.last(name) if record.valid else None
                out[name] = last.status if last is not None else ("invalid" if not record.valid else None)
            return out
