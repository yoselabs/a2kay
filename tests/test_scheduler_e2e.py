"""e2e: the in-serve scheduler fires a due job through the spoke into the core.

The keystone proof of a2kay-job-scheduler. The parent holds the single-writer
DuckDB open (``build_components``) and serves the ``0600`` UDS spoke via
``serve_spoke`` over loopback TCP (a2kay's own internal FastMCP — sunset). A scheduled
sample job (``schedule: "1s"``, never run → due immediately) is dropped in the
vault; we drive the scheduler's ``tick`` directly with ``spoke_url`` bound to the
live socket. The scheduler dispatches the job off the event loop through the
loopback ``JobSpawner``; its ``ctx`` create/read/update funnel back through the
one core.

This is the scheduler counterpart to ``test_job_loopback_e2e``: success *while
the parent holds the DB* proves the child opened no store of its own. We also
assert the run was recorded to durable history and the per-run lease was revoked.

a2kay uses ``asyncio.run`` (no pytest-asyncio); dispatch is blocking, so it runs
in an executor thread while the event loop keeps serving the spoke.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import pytest

from a2kay.services.jobs.history import RunHistoryStore
from a2kay.services.jobs.scheduler import JobScheduler
from a2kay.services.jobs.spawner import JobSpawner
from a2kay.services.jobs.trust import TrustStore
from tests._spoke_rig import serve_spoke
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.net

# A scheduled job (due immediately: never run) whose ctx create/read/update must
# funnel back through the core over the spoke. Written inline — it is the e2e's
# fixture, not a shipped sample.
_SCHEDULED_JOB = (
    '__a2kay_job__ = {"name": "scheduled-proof", "schedule": "1s", "timeout_seconds": 60}\n'
    "\n"
    "def run(ctx):\n"
    '    ctx.create(type_="project", id_="778", slug="scheduled-proof", frontmatter={"title": "Scheduled Proof"})\n'
    '    version = ctx.read(type_="project", id_="778").version\n'
    '    ctx.update(type_="project", id_="778", version=version, frontmatter={"extra": {"scheduled": True}})\n'
    '    return {"id": "778"}\n'
)


def test_scheduler_fires_a_due_job_through_the_spoke_into_the_core(tmp_path: Path, monkeypatch: Any) -> None:
    components = init_and_build("scheduler-e2e", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    layout = components.layout

    # Drop the scheduled job into the vault and trust it.
    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    (layout.jobs_dir / "scheduled_proof.py").write_text(_SCHEDULED_JOB, encoding="utf-8")
    TrustStore(layout.trust_path).grant(layout.vault_root, layout.jobs_dir)

    # Capture the lease the spawner mints, to assert it is revoked afterward.
    minted: list[str] = []
    real_mint = components.leases.mint
    monkeypatch.setattr(components.leases, "mint", lambda **kw: minted.append(real_mint(**kw)) or minted[-1])

    # A short ABSOLUTE socket path (macOS 104-byte sun_path cap).

    # The scheduler's own durable run-history handle (the single writer in serve).
    history = RunHistoryStore.open(layout.runs_db)

    async def scenario() -> None:
        async with serve_spoke(components) as uds:
            spawner = JobSpawner(layout, components.leases)
            scheduler = JobScheduler(layout=layout, spawner=spawner, history=history, spoke_url=uds)
            # One tick: the due scheduled job is dispatched off-loop; drain
            # awaits the dispatch so we can assert against its outcome.
            await scheduler.tick()
            await scheduler.drain()

            # The parent — same single-writer store — sees the job's writes.
            read = await components.entity_router.read(type_="project", id_="778")
            assert read.frontmatter["extra"]["scheduled"] is True

    asyncio.run(scenario())

    # The run was recorded to durable history (survives a serve restart).
    row = history.last("scheduled-proof")
    assert row is not None
    assert row.status == "success", row.error
    history.close()

    # The lease was minted for the run and no longer resolves (revoked on exit).
    assert minted, "the scheduler never dispatched (no lease minted)"
    assert components.leases.resolve(minted[0]) is None
