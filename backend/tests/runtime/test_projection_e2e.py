from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest

from a2kay.services.jobs.history import RunHistoryStore
from a2kay.services.jobs.scheduler import JobScheduler
from a2kay.services.jobs.spawner import JobSpawner
from a2kay.services.jobs.trust import TrustStore
from a2kay.wire.models import Attach
from tests._spoke_rig import serve_spoke
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = [pytest.mark.net, pytest.mark.bundled_jobs]


def _drop(tmp_path: Path, name: str, data: bytes) -> str:
    p = tmp_path / "_ingest" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return str(p)


_HTML = b"<html><body><h1>Deck</h1><p>hello projection world</p></body></html>"


def test_projecting_create_fires_projection_job_and_fills_the_region(tmp_path: Path) -> None:
    components = init_and_build("projection-e2e", vault_root=tmp_path / "vault", config_root=tmp_path / "config", plugin="numbered")
    layout = components.layout

    TrustStore(layout.trust_path).grant(layout.vault_root, layout.jobs_dir)

    history = RunHistoryStore.open(layout.runs_db)

    async def scenario() -> None:
        await components.entity_router.create(type_="project", id_="136", title="a2kay", body="Notes.\n")

        async with serve_spoke(components) as uds:
            spawner = JobSpawner(layout, components.leases)
            scheduler = JobScheduler(layout=layout, spawner=spawner, history=history, spoke_url=uds)
            unsubscribe = components.events.subscribe(scheduler.on_change)
            try:
                await components.entity_router.create(
                    type_="doc",
                    id_="deck",
                    parent="project/136",
                    title="Deck",
                    attach=Attach(local_file=_drop(tmp_path, "deck.html", _HTML), role="source"),
                )
                for _ in range(50):
                    await asyncio.sleep(0.1)
                    await scheduler.drain()
                    read = await components.entity_router.read(ref="doc/deck")
                    projection = read.meta.attachments[0].projection
                    if projection is not None and projection.status == "done":
                        break
            finally:
                unsubscribe()

            read = await components.entity_router.read(ref="doc/deck")
            projection = read.meta.attachments[0].projection
            assert projection is not None
            assert (projection.status, projection.file) == ("done", "deck.html.md")
            assert "hello projection world" not in read.body.lower()
            text = await components.entity_router.attachment(ref="doc/deck", name="deck.html", format_="text")
            assert text.text is not None
            assert "hello projection world" in text.text.lower()

    asyncio.run(scenario())

    row = history.last("project-attachment")
    assert row is not None
    assert row.status == "success", row.error
    history.close()
