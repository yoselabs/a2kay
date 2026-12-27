"""e2e: a committed write fires a trigger-matching job through the spoke into the core.

The keystone proof of a2kay-change-events. The parent holds the single-writer
DuckDB and serves the `0600` UDS spoke. A job declares `triggers: ["note.created"]`
(no schedule) and creates a *project* (a different kind, so its own write can't
re-trigger it). We subscribe the dispatcher (`scheduler.on_change`) to the change
bus, then `create` a note through the core while the spoke serves: the write
publishes a ChangeEvent, the dispatcher matches the trigger and fires the job off
the loop through the loopback spawner, and the job's `ctx` write lands back in the
core.

The triggered counterpart of the scheduled run in
`tests/usecases/jobs/a_job_reads_and_writes_through_the_spoke.feature`: success while the parent holds the DB proves
the child opened no store of its own. We also assert the run was recorded and the
per-run lease revoked.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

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

# Triggered by a note.created; writes a project (distinct kind → no self-trigger).
_TRIGGERED_JOB = (
    '__a2kay_job__ = {"name": "on-note", "triggers": ["note.created"], "timeout_seconds": 60}\n'
    "\n"
    "def run(ctx):\n"
    '    ctx.create(type_="project", id_="779", title="From Trigger", body="Made by the job.")\n'
    '    return {"id": "779"}\n'
)


def test_a_committed_write_fires_a_triggered_job_through_the_spoke(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    components = init_and_build("events-e2e", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    layout = components.layout

    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    (layout.jobs_dir / "on_note.py").write_text(_TRIGGERED_JOB, encoding="utf-8")
    TrustStore(layout.trust_path).grant(layout.vault_root, layout.jobs_dir)

    minted: list[str] = []
    real_mint = components.leases.mint
    monkeypatch.setattr(components.leases, "mint", lambda **kw: minted.append(real_mint(**kw)) or minted[-1])

    history = RunHistoryStore.open(layout.runs_db)

    async def scenario() -> None:
        async with serve_spoke(components) as uds:
            spawner = JobSpawner(layout, components.leases)
            scheduler = JobScheduler(layout=layout, spawner=spawner, history=history, spoke_url=uds)
            unsubscribe = components.events.subscribe(scheduler.on_change)
            try:
                # A committed write publishes note.created → dispatcher fires on-note.
                await components.entity_router.create(type_="note", title="Trigger")
                await asyncio.sleep(0.1)  # let on_change's handler discover + schedule
                await scheduler.drain()
            finally:
                unsubscribe()

            # The triggered job's write landed in the core (parent read).
            read = await components.entity_router.read(ref="project/779")
            assert read.title == "From Trigger"

    asyncio.run(scenario())

    row = history.last("on-note")
    assert row is not None
    assert row.status == "success", row.error
    history.close()

    assert minted, "the dispatcher never fired the triggered job (no lease minted)"
    assert components.leases.resolve(minted[0]) is None
