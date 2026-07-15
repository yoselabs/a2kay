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
from contextlib import suppress
from pathlib import Path
from typing import Any

from a2kay.app import build_components
from a2kay.core.typed_errors import NotFoundError
from a2kay.services.jobs.history import RunHistoryStore
from a2kay.services.jobs.scheduler import JobScheduler
from a2kay.services.jobs.spawner import JobSpawner
from a2kay.services.jobs.trust import TrustStore
from a2kay.uds_transport import serve_over_uds
from tests._spoke_rig import spoke_app

# Triggered by note.updated; writes a project (distinct kind → no self-trigger).
_TRIGGERED_JOB = (
    '__a2kay_job__ = {"name": "on-note-edit", "triggers": ["note.updated"], "timeout_seconds": 60}\n'
    "\n"
    "def run(ctx):\n"
    '    ctx.create(type_="project", id_="881", slug="from-reconcile", frontmatter={"title": "From Reconcile"})\n'
    '    return {"id": "881"}\n'
)


def test_out_of_band_edit_reconciled_in_process_fires_a_triggered_job(tmp_path: Path, short_sock_dir: Path, monkeypatch: Any) -> None:
    components = build_components("reconcile-e2e", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    layout = components.layout

    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    (layout.jobs_dir / "on_note_edit.py").write_text(_TRIGGERED_JOB, encoding="utf-8")
    TrustStore(layout.trust_path).grant(layout.vault_root, layout.jobs_dir)

    minted: list[str] = []
    real_mint = components.leases.mint
    monkeypatch.setattr(components.leases, "mint", lambda **kw: minted.append(real_mint(**kw)) or minted[-1])

    # A short ABSOLUTE socket path (macOS 104-byte sun_path cap).
    sock = str(short_sock_dir / "spoke.sock")
    history = RunHistoryStore.open(layout.runs_db)

    async def scenario() -> None:
        # A tracked note exists and is indexed (through the normal write path).
        await components.entity_router.create(type_="note", id_="orient", slug="orient", frontmatter={"title": "Orient"})

        async with serve_over_uds(spoke_app(components), sock) as uds:
            spawner = JobSpawner(layout, components.leases)
            scheduler = JobScheduler(layout=layout, spawner=spawner, history=history, spoke_uds=uds)
            unsubscribe = components.events.subscribe(scheduler.on_change)
            try:
                # Mutate the note's file ON DISK, out-of-band (a git-pull-like edit).
                note_path = layout.vault_root / "Notes" / "orient.md"
                note_path.write_text(note_path.read_text(encoding="utf-8") + "\n\nEdited out of band.\n", encoding="utf-8")

                # Reconcile IN-PROCESS → publishes note.updated → dispatcher fires on-note-edit.
                report = await components.admin_router.reconcile()
                assert "Notes/orient.md" in report.modified

                # The triggered job's write landed in the core (parent read). Bounded
                # poll: on_change schedules the dispatch off-loop, and the loopback
                # subprocess + UDS handshake add latency — drain + retry until it lands.
                read = None
                for _ in range(50):
                    await asyncio.sleep(0.1)
                    await scheduler.drain()
                    with suppress(NotFoundError):
                        read = await components.entity_router.read(type_="project", id_="881")
                        break
                assert read is not None, "reconcile's triggered job never wrote project/881"
                assert read.frontmatter["title"] == "From Reconcile"
            finally:
                unsubscribe()

    asyncio.run(scenario())

    row = history.last("on-note-edit")
    assert row is not None
    assert row.status == "success", row.error
    history.close()

    assert minted, "reconcile never fired the triggered job (no lease minted)"
    assert components.leases.resolve(minted[0]) is None
