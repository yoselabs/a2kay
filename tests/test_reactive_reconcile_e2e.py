"""e2e: an out-of-band edit reconciled in-process fires a triggered job (reactive-reconcile).

The keystone proof of a2kay-reactive-reconcile. The parent holds the single-writer
DuckDB and serves the `0600` UDS spoke, with the folded trigger dispatcher
subscribed to the change bus. We mutate a tracked file ON DISK directly (bypassing
the entity write path, the way a git pull does), then run `admin reconcile`
IN-PROCESS. Reconcile detects the divergence, publishes a `ChangeEvent`, and the
dispatcher fires the trigger-matching job off-loop through the loopback spawner —
its write landing back in the core while the parent holds the DB.

Counterpart to `test_change_events_e2e` (whose source was a tool-call write): here
the source is reconcile, proving the dispatcher is event-source-agnostic. The inline
job (NOT a bundled sample — avoids a2lint RG001) triggers on `note.updated` and
writes a `project` (distinct kind → no self-trigger).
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

# Triggered by note.updated; writes a project (distinct kind → no self-trigger).
_TRIGGERED_JOB = (
    '__a2kay_job__ = {"name": "on-note-edit", "triggers": ["note.updated"], "timeout_seconds": 60}\n'
    "\n"
    "def run(ctx):\n"
    '    ctx.create(type="project", id="881", slug="from-reconcile", frontmatter={"title": "From Reconcile"})\n'
    '    return {"id": "881"}\n'
)


@dataclass(frozen=True)
class _ServeContext:
    internal_uds: str | None
    transport: str = "http"


def test_out_of_band_edit_reconciled_in_process_fires_a_triggered_job(tmp_path: Path, monkeypatch: Any) -> None:
    components = build_components("reconcile-e2e", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    app = app_from_components(components)
    runtime = build(app)
    layout = components.layout

    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    (layout.jobs_dir / "on_note_edit.py").write_text(_TRIGGERED_JOB, encoding="utf-8")
    TrustStore(layout.trust_path).grant(layout.vault_root, layout.jobs_dir)

    minted: list[str] = []
    real_mint = components.leases.mint
    monkeypatch.setattr(components.leases, "mint", lambda **kw: minted.append(real_mint(**kw)) or minted[-1])

    monkeypatch.chdir(tmp_path)
    uds = "spoke.sock"
    ctx = _ServeContext(internal_uds=uds)
    history = RunHistoryStore.open(layout.runs_db)

    async def scenario() -> None:
        # A tracked note exists and is indexed (through the normal write path).
        await components.entity_router.create(entity_type="note", id="orient", slug="orient", frontmatter={"title": "Orient"})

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
                    # Mutate the note's file ON DISK, out-of-band (a git-pull-like edit).
                    note_path = layout.vault_root / "Notes" / "orient.md"
                    note_path.write_text(note_path.read_text(encoding="utf-8") + "\n\nEdited out of band.\n", encoding="utf-8")

                    # Reconcile IN-PROCESS → publishes note.updated → dispatcher fires on-note-edit.
                    report = await components.admin_router.reconcile()
                    assert "Notes/orient.md" in report.modified
                    await asyncio.sleep(0.1)  # let on_change discover + schedule
                    await scheduler.drain()

                    # The triggered job's write landed in the core (parent read).
                    read = await components.entity_router.read(entity_type="project", id="881")
                    assert read.frontmatter["title"] == "From Reconcile"
                finally:
                    unsubscribe()
        finally:
            server.should_exit = True
            await serve_task

    asyncio.run(scenario())

    row = history.last("on-note-edit")
    assert row is not None
    assert row.status == "success", row.error
    history.close()

    assert minted, "reconcile never fired the triggered job (no lease minted)"
    assert components.leases.resolve(minted[0]) is None
