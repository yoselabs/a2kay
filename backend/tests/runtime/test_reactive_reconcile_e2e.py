from __future__ import annotations

import asyncio
from contextlib import suppress
from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import NotFoundError
from a2kay.services.jobs.history import RunHistoryStore
from a2kay.services.jobs.scheduler import JobScheduler
from a2kay.services.jobs.spawner import JobSpawner
from a2kay.services.jobs.trust import TrustStore
from tests._spoke_rig import serve_spoke
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.net

_TRIGGERED_JOB = (
    '__a2kay_job__ = {"name": "on-note-edit", "triggers": ["note.updated"], "timeout_seconds": 60}\n'
    "\n"
    "def run(ctx):\n"
    '    ctx.create(type_="project", id_="881", title="From Reconcile", body="Made by the job.")\n'
    '    return {"id": "881"}\n'
)


def test_out_of_band_edit_reconciled_in_process_fires_a_triggered_job(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    components = init_and_build("reconcile-e2e", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    layout = components.layout

    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    (layout.jobs_dir / "on_note_edit.py").write_text(_TRIGGERED_JOB, encoding="utf-8")
    TrustStore(layout.trust_path).grant(layout.vault_root, layout.jobs_dir)

    minted: list[str] = []
    real_mint = components.leases.mint
    monkeypatch.setattr(components.leases, "mint", lambda **kw: minted.append(real_mint(**kw)) or minted[-1])

    history = RunHistoryStore.open(layout.runs_db)

    async def scenario() -> None:
        await components.entity_router.create(type_="note", id_="orient", title="Orient")

        async with serve_spoke(components) as uds:
            spawner = JobSpawner(layout, components.leases)
            scheduler = JobScheduler(layout=layout, spawner=spawner, history=history, spoke_url=uds)
            unsubscribe = components.events.subscribe(scheduler.on_change)
            try:
                note_path = layout.vault_root / "Notes" / "orient.md"
                note_path.write_text(note_path.read_text(encoding="utf-8") + "\n\nEdited out of band.\n", encoding="utf-8")

                report = await components.admin_router.reconcile()
                assert "Notes/orient.md" in report.modified

                read = None
                for _ in range(50):
                    await asyncio.sleep(0.1)
                    await scheduler.drain()
                    with suppress(NotFoundError):
                        read = await components.entity_router.read(ref="project/881")
                        break
                assert read is not None, "reconcile's triggered job never wrote project/881"
                assert read.title == "From Reconcile"
            finally:
                unsubscribe()

    asyncio.run(scenario())

    row = history.last("on-note-edit")
    assert row is not None
    assert row.status == "success", row.error
    history.close()

    assert minted, "reconcile never fired the triggered job (no lease minted)"
    assert components.leases.resolve(minted[0]) is None
