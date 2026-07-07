"""e2e: the folded trigger service regenerates the identity overlay through the spoke.

The keystone proof of a2kay-profile-regen. The parent holds the single-writer
DuckDB and serves the `0600` UDS spoke. An inline job (NOT the bundled sample —
avoids a2lint RG001, and stays offline by writing a deterministic overlay instead
of calling the real LLM) declares both a `schedule` and `triggers: ["profile.updated"]`.

We drive BOTH arms of the one folded service (ADR 0024):
- schedule: `scheduler.tick()` fires the due job;
- trigger: an `update` to `profile/me` publishes `profile.updated`, and the
  subscribed dispatcher fires the same job.

Either way the job's `ctx.write_distilled` funnels over the spoke and the overlay
`Profile/me.distilled.md` is written by the core (parent) while it holds the DB —
success proves the child opened no store. We then assert discovery reads the real
overlay (no longer a stub), the run was recorded, and the per-run lease revoked.

(The bundled job's kernel+backlinks+LLM logic is unit-tested separately in
`tests/services/jobs/test_profile_regen.py` with a stub LLM.)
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

# Fires on a clock AND on profile.updated; writes a deterministic overlay (offline).
_E2E_JOB = (
    '__a2kay_job__ = {"name": "profile-regen-e2e", "schedule": "1s", "triggers": ["profile.updated"], "timeout_seconds": 60}\n'
    "\n"
    "def run(ctx):\n"
    '    kernel = ctx.read(type_="profile", id_="me")\n'
    '    ctx.write_distilled(type_="profile", id_="me", body="DISTILLED OVERLAY :: " + (kernel.body or "")[:24])\n'
    '    return {"distilled": True}\n'
)


@dataclass(frozen=True)
class _ServeContext:
    internal_uds: str | None
    transport: str = "http"


def test_profile_regen_fires_via_schedule_and_trigger_and_writes_the_overlay(tmp_path: Path, monkeypatch: Any) -> None:
    components = build_components("regen-e2e", vault_root=tmp_path / "vault", config_root=tmp_path / "config", pack="k")
    app = app_from_components(components)
    runtime = build(app)
    layout = components.layout

    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    (layout.jobs_dir / "profile_regen_e2e.py").write_text(_E2E_JOB, encoding="utf-8")
    TrustStore(layout.trust_path).grant(layout.vault_root, layout.jobs_dir)

    minted: list[str] = []
    real_mint = components.leases.mint
    monkeypatch.setattr(components.leases, "mint", lambda **kw: minted.append(real_mint(**kw)) or minted[-1])

    monkeypatch.chdir(tmp_path)
    uds = "spoke.sock"
    ctx = _ServeContext(internal_uds=uds)
    history = RunHistoryStore.open(layout.runs_db)

    async def scenario() -> None:
        # The kernel must exist for the job to read and for `profile.updated` to fire.
        await components.entity_router.create(type_="profile", id_="me", frontmatter={"title": "Robin"})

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
                    # --- schedule arm: a due job (no prior run) fires on tick ---------
                    await scheduler.tick()
                    await scheduler.drain()
                    assert minted, "the schedule arm never fired the job (no lease minted)"

                    overlay = layout.vault_root / "Profile" / "me.distilled.md"
                    assert overlay.exists(), "schedule-fired job did not write the overlay through the core"
                    assert "DISTILLED OVERLAY" in overlay.read_text(encoding="utf-8")

                    # discovery now reads the real overlay, not the kernel.
                    user = discovery.user_section(layout)
                    assert user.source == "me.distilled.md"
                    assert "DISTILLED OVERLAY" in (user.text or "")

                    # --- trigger arm: a kernel update fires the same job -------------
                    minted.clear()
                    await components.entity_router.update(type_="profile", id_="me", frontmatter={"title": "Robin II"})
                    await asyncio.sleep(0.1)  # let on_change discover + schedule
                    await scheduler.drain()
                    assert minted, "the trigger arm never fired the job on profile.updated"
                finally:
                    unsubscribe()
        finally:
            server.should_exit = True
            await serve_task

    asyncio.run(scenario())

    row = history.last("profile-regen-e2e")
    assert row is not None
    assert row.status == "success", row.error
    history.close()

    # Every per-run lease was revoked after the run.
    for token in minted:
        assert components.leases.resolve(token) is None
