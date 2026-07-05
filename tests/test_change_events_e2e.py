"""e2e: a committed write fires a trigger-matching job through the spoke into the core.

The keystone proof of a2kay-change-events. The parent holds the single-writer
DuckDB and serves the `0600` UDS spoke. A job declares `triggers: ["note.created"]`
(no schedule) and creates a *project* (a different kind, so its own write can't
re-trigger it). We subscribe the dispatcher (`scheduler.on_change`) to the change
bus, then `create` a note through the core while the spoke serves: the write
publishes a ChangeEvent, the dispatcher matches the trigger and fires the job off
the loop through the loopback spawner, and the job's `ctx` write lands back in the
core.

Counterpart to `test_scheduler_e2e`: success while the parent holds the DB proves
the child opened no store of its own. We also assert the run was recorded and the
per-run lease revoked.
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

# Triggered by a note.created; writes a project (distinct kind → no self-trigger).
_TRIGGERED_JOB = (
    '__a2kay_job__ = {"name": "on-note", "triggers": ["note.created"], "timeout_seconds": 60}\n'
    "\n"
    "def run(ctx):\n"
    '    ctx.create(type="project", id="779", slug="from-trigger", frontmatter={"title": "From Trigger"})\n'
    '    return {"id": "779"}\n'
)


@dataclass(frozen=True)
class _ServeContext:
    internal_uds: str | None
    transport: str = "http"


def test_a_committed_write_fires_a_triggered_job_through_the_spoke(tmp_path: Path, monkeypatch: Any) -> None:
    components = build_components("events-e2e", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    app = app_from_components(components)
    runtime = build(app)
    layout = components.layout

    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    (layout.jobs_dir / "on_note.py").write_text(_TRIGGERED_JOB, encoding="utf-8")
    TrustStore(layout.trust_path).grant(layout.vault_root, layout.jobs_dir)

    minted: list[str] = []
    real_mint = components.leases.mint
    monkeypatch.setattr(components.leases, "mint", lambda **kw: minted.append(real_mint(**kw)) or minted[-1])

    monkeypatch.chdir(tmp_path)
    uds = "spoke.sock"
    ctx = _ServeContext(internal_uds=uds)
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
                unsubscribe = components.events.subscribe(scheduler.on_change)
                try:
                    # A committed write publishes note.created → dispatcher fires on-note.
                    await components.entity_router.create(entity_type="note", slug="trigger-note", frontmatter={"title": "Trigger"})
                    await asyncio.sleep(0.1)  # let on_change's handler discover + schedule
                    await scheduler.drain()
                finally:
                    unsubscribe()

                # The triggered job's write landed in the core (parent read).
                read = await components.entity_router.read(entity_type="project", id="779")
                assert read.frontmatter["title"] == "From Trigger"
        finally:
            server.should_exit = True
            await serve_task

    asyncio.run(scenario())

    row = history.last("on-note")
    assert row is not None
    assert row.status == "success", row.error
    history.close()

    assert minted, "the dispatcher never fired the triggered job (no lease minted)"
    assert components.leases.resolve(minted[0]) is None
