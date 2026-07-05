"""e2e: the in-serve scheduler fires a due job through the spoke into the core.

The keystone proof of a2kay-job-scheduler. The parent holds the single-writer
DuckDB open (``build_components`` + a held runtime) and serves the ``0600`` UDS
spoke. A scheduled sample job (``schedule: "1s"``, never run → due immediately)
is dropped in the vault; we drive the scheduler's ``tick`` directly with a
``ServeContext(internal_uds=uds)`` while the spoke serves. The scheduler
dispatches the job off the event loop through the loopback ``JobSpawner``; its
``ctx`` create/read/update funnel back through the one core.

This is the scheduler counterpart to ``test_job_loopback_e2e``: success *while
the parent holds the DB* proves the child opened no store of its own. We also
assert the run was recorded to durable history and the per-run lease was revoked.

a2kay uses ``asyncio.run`` (no pytest-asyncio); dispatch is blocking, so it runs
in an executor thread while the event loop keeps serving the spoke.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import uvicorn
from a2kit.packages.http import build_http_app
from a2kit.packages.serve import _make_uds_socket
from a2kit.runtime import build

from a2kay.app import app_from_components, build_components
from a2kay.services.jobs.history import RunHistoryStore
from a2kay.services.jobs.scheduler import JobScheduler
from a2kay.services.jobs.spawner import JobSpawner
from a2kay.services.jobs.trust import TrustStore

# A scheduled job (due immediately: never run) whose ctx create/read/update must
# funnel back through the core over the spoke. Written inline — it is the e2e's
# fixture, not a shipped sample.
_SCHEDULED_JOB = (
    '__a2kay_job__ = {"name": "scheduled-proof", "schedule": "1s", "timeout_seconds": 60}\n'
    "\n"
    "def run(ctx):\n"
    '    ctx.create(type="project", id="778", slug="scheduled-proof", frontmatter={"title": "Scheduled Proof"})\n'
    '    ctx.update(type="project", id="778", frontmatter={"scheduled": True})\n'
    '    return {"id": "778"}\n'
)


@dataclass(frozen=True)
class _ServeContext:
    """Stand-in for a2kit's on-serve ServeContext (the hook is gated in a2kit)."""

    internal_uds: str | None
    transport: str = "http"


def test_scheduler_fires_a_due_job_through_the_spoke_into_the_core(tmp_path: Path, monkeypatch: Any) -> None:
    components = build_components("scheduler-e2e", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    app = app_from_components(components)
    runtime = build(app)
    layout = components.layout

    # Drop the scheduled job into the vault and trust it.
    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    (layout.jobs_dir / "scheduled_proof.py").write_text(_SCHEDULED_JOB, encoding="utf-8")
    TrustStore(layout.trust_path).grant(layout.vault_root, layout.jobs_dir)

    # Capture the lease the spawner mints, to assert it is revoked afterward.
    minted: list[str] = []
    real_mint = components.leases.mint
    monkeypatch.setattr(components.leases, "mint", lambda **kw: minted.append(real_mint(**kw)) or minted[-1])

    # AF_UNIX paths are length-capped on macOS; use a short relative name and run
    # the child from the same cwd so it resolves the same socket.
    monkeypatch.chdir(tmp_path)
    uds = "spoke.sock"
    ctx = _ServeContext(internal_uds=uds)

    # The scheduler's own durable run-history handle (the single writer in serve).
    history = RunHistoryStore.open(layout.runs_db)

    async def scenario() -> None:
        spoke = build_http_app(runtime, auth_target="internal")
        sock = _make_uds_socket(uds)
        server = uvicorn.Server(uvicorn.Config(spoke, log_level="warning"))
        serve_task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with runtime:
                for _ in range(500):
                    if server.started:
                        break
                    await asyncio.sleep(0.01)
                assert server.started, "spoke uvicorn did not start"

                spawner = JobSpawner(layout, components.leases)
                scheduler = JobScheduler(layout=layout, spawner=spawner, history=history, spoke_uds=ctx.internal_uds)
                # One tick: the due scheduled job is dispatched off-loop; drain
                # awaits the dispatch so we can assert against its outcome.
                await scheduler.tick()
                await scheduler.drain()

                # The parent — same single-writer store — sees the job's writes.
                read = await components.entity_router.read(entity_type="project", id="778")
                assert read.frontmatter["scheduled"] is True
        finally:
            server.should_exit = True
            await serve_task

    asyncio.run(scenario())

    # The run was recorded to durable history (survives a serve restart).
    row = history.last("scheduled-proof")
    assert row is not None
    assert row.status == "success", row.error
    history.close()

    # The lease was minted for the run and no longer resolves (revoked on exit).
    assert minted, "the scheduler never dispatched (no lease minted)"
    assert components.leases.resolve(minted[0]) is None
