"""e2e: the folded trigger service regenerates the context overlay through the spoke.

The keystone proof of a2kay-intro-regen. The parent holds the single-writer DuckDB
and serves the `0600` UDS spoke. An inline job (NOT the bundled sample — avoids
a2lint RG001, and stays offline by writing a deterministic overlay instead of
calling the real LLM) is schedule-only (no triggers, like the real intro-regen).

`scheduler.tick()` fires the due job; its `ctx.write_context_overlay` funnels over
the spoke and `.a2kay/context.distilled.md` is written by the core (parent) while it
holds the DB — success proves the child opened no store. We then assert discovery's
memory section reads the real overlay (`context` no longer None), the run was
recorded, and the per-run lease revoked.

(The bundled job's activity-sampling + LLM logic is unit-tested separately in
`tests/services/jobs/test_intro_regen.py` with a stub LLM.)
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
from a2kay.services import discovery
from a2kay.services.jobs.history import RunHistoryStore
from a2kay.services.jobs.scheduler import JobScheduler
from a2kay.services.jobs.spawner import JobSpawner
from a2kay.services.jobs.trust import TrustStore

# Schedule-only (no triggers); writes a deterministic context overlay (offline).
_E2E_JOB = (
    '__a2kay_job__ = {"name": "intro-regen-e2e", "schedule": "1s", "timeout_seconds": 60}\n'
    "\n"
    "def run(ctx):\n"
    '    ctx.write_context_overlay(body="ACTIVE CONTEXT :: shipping discovery")\n'
    '    return {"distilled": True}\n'
)


@dataclass(frozen=True)
class _ServeContext:
    internal_uds: str | None
    transport: str = "http"


def test_intro_regen_fires_on_schedule_and_writes_the_context_overlay(tmp_path: Path, monkeypatch: Any) -> None:
    components = build_components("intro-regen-e2e", vault_root=tmp_path / "vault", config_root=tmp_path / "config", pack="k")
    app = app_from_components(components)
    runtime = build(app)
    layout = components.layout

    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    (layout.jobs_dir / "intro_regen_e2e.py").write_text(_E2E_JOB, encoding="utf-8")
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
                # A due job (no prior run) fires on tick; its write funnels through the core.
                await scheduler.tick()
                await scheduler.drain()
                assert minted, "the schedule arm never fired the job (no lease minted)"

                overlay = layout.context_distilled_path
                assert overlay.exists(), "scheduled job did not write the context overlay through the core"
                assert "ACTIVE CONTEXT" in overlay.read_text(encoding="utf-8")

                # discovery's memory section now serves the real overlay (was None).
                memory = discovery.memory_section(layout, components.graph)
                assert memory.context is not None
                assert "ACTIVE CONTEXT" in memory.context
        finally:
            server.should_exit = True
            await serve_task

    asyncio.run(scenario())

    row = history.last("intro-regen-e2e")
    assert row is not None
    assert row.status == "success", row.error
    history.close()

    # Every per-run lease was revoked after the run.
    for token in minted:
        assert components.leases.resolve(token) is None
