"""e2e: a projecting create fires the projection job through the spoke into the core.

The keystone proof of attachment-projection. The parent holds the single-writer
DuckDB and serves the 0600 UDS spoke, with the folded trigger dispatcher subscribed
to the change bus. We create an ``artifact`` (a projecting kind) with an inline html
source attachment through the core: the write marks it ``projection_status: pending``
and publishes ``artifact.created``, the dispatcher fires the bundled
``project-attachment`` job off-loop through the loopback spawner (passing the changed
node uri as args), and the job — reading the source attachment, running the light html
converter, and writing the managed body region via ``ctx.update`` — lands the projected
body + ``done`` status back in the core while the parent holds the DB.

Uses html (trafilatura) to keep CI light. Counterpart to
``test_change_events_e2e``; here the triggered job writes back to the SAME entity
(idempotent managed region + the pending-guard break the self-trigger loop).
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest

from a2kay.services.jobs.history import RunHistoryStore
from a2kay.services.jobs.scheduler import JobScheduler
from a2kay.services.jobs.spawner import JobSpawner
from a2kay.services.jobs.trust import TrustStore
from a2kay.services.projection import PROJECTION_END, PROJECTION_START
from a2kay.wire.models import Attach
from tests._spoke_rig import serve_spoke
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.net


def _drop(tmp_path: Path, name: str, data: bytes) -> str:
    """Stage ``data`` as a real file named ``name``; return its path for ``attach.local_file``.

    Bytes reach the vault only via a path the server reads itself — the inline
    ``file: bytes`` param is gone (attachment-ingestion §1).
    """
    p = tmp_path / "_ingest" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return str(p)


_HTML = b"<html><body><h1>Deck</h1><p>hello projection world</p></body></html>"


def test_projecting_create_fires_projection_job_and_fills_the_region(tmp_path: Path) -> None:
    # Only the job under test ships: the scheduler would start every trusted job it finds.
    components = init_and_build(
        "projection-e2e", vault_root=tmp_path / "vault", config_root=tmp_path / "config", plugin="numbered", jobs=("project_attachment",)
    )
    layout = components.layout

    # Trust the vault, so the reactive dispatch runs the job.
    TrustStore(layout.trust_path).grant(layout.vault_root, layout.jobs_dir)

    # A short ABSOLUTE socket path (macOS 104-byte sun_path cap).
    history = RunHistoryStore.open(layout.runs_db)

    async def scenario() -> None:
        # A parent project exists (artifact is a child of project via composition).
        await components.entity_router.create(type_="project", id_="136", title="a2kay", body="Notes.\n")

        async with serve_spoke(components) as uds:
            spawner = JobSpawner(layout, components.leases)
            scheduler = JobScheduler(layout=layout, spawner=spawner, history=history, spoke_url=uds)
            unsubscribe = components.events.subscribe(scheduler.on_change)
            try:
                # Create the projecting artifact with an inline source attachment:
                # marks pending + publishes artifact.created → project-attachment fires.
                await components.entity_router.create(
                    type_="artifact",
                    id_="deck",
                    parent="project/136",
                    title="Deck",
                    attach=Attach(local_file=_drop(tmp_path, "deck.html", _HTML), role="source"),
                )
                # Let the reactive dispatch (and any self-trigger re-fire) settle.
                for _ in range(50):
                    await asyncio.sleep(0.1)
                    await scheduler.drain()
                    read = await components.entity_router.read(ref="artifact/deck")
                    if read.meta.projection is not None and read.meta.projection.status == "done":
                        break
            finally:
                unsubscribe()

            read = await components.entity_router.read(ref="artifact/deck")
            # The read surfaces projection state in meta, never in fields.
            assert read.meta.projection is not None
            assert read.meta.projection.status == "done"
            assert "projection_status" not in read.fields
            # The managed region holds the converted markdown.
            assert PROJECTION_START in read.body
            assert PROJECTION_END in read.body
            assert "hello projection world" in read.body.lower()

    asyncio.run(scenario())

    row = history.last("project-attachment")
    assert row is not None
    assert row.status == "success", row.error
    history.close()
