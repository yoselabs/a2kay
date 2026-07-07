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

Uses html (trafilatura, no docling model download) to keep CI light. Counterpart to
``test_change_events_e2e``; here the triggered job writes back to the SAME entity
(idempotent managed region + the pending-guard break the self-trigger loop).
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
from a2kay.services.projection import PROJECTION_END, PROJECTION_START

_HTML = b"<html><body><h1>Deck</h1><p>hello projection world</p></body></html>"


@dataclass(frozen=True)
class _ServeContext:
    internal_uds: str | None
    transport: str = "http"


def test_projecting_create_fires_projection_job_and_fills_the_region(tmp_path: Path, monkeypatch: Any) -> None:
    components = build_components("projection-e2e", vault_root=tmp_path / "vault", config_root=tmp_path / "config", pack="k")
    app = app_from_components(components)
    runtime = build(app)
    layout = components.layout

    # The bundled project-attachment job is installed by build_components; trust the vault.
    TrustStore(layout.trust_path).grant(layout.vault_root, layout.jobs_dir)

    monkeypatch.chdir(tmp_path)
    uds = "spoke.sock"
    ctx = _ServeContext(internal_uds=uds)
    history = RunHistoryStore.open(layout.runs_db)

    async def scenario() -> None:
        # A parent project exists (artifact is a child of project via composition).
        await components.entity_router.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"})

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
                    # Create the projecting artifact with an inline source attachment:
                    # marks pending + publishes artifact.created → project-attachment fires.
                    await components.entity_router.create(
                        type_="artifact",
                        slug="deck",
                        parent="136",
                        frontmatter={"parent": "136", "title": "Deck"},
                        file=_HTML,
                        attachment_name="deck.html",
                        attachment_role="source",
                    )
                    # Let the reactive dispatch (and any self-trigger re-fire) settle.
                    for _ in range(50):
                        await asyncio.sleep(0.1)
                        await scheduler.drain()
                        read = await components.entity_router.read(type_="artifact", id_="deck")
                        if read.frontmatter.get("projection_status") == "done":
                            break
                finally:
                    unsubscribe()

                read = await components.entity_router.read(type_="artifact", id_="deck")
                assert read.frontmatter.get("projection_status") == "done"
                # The managed region holds the converted markdown.
                assert PROJECTION_START in read.body
                assert PROJECTION_END in read.body
                assert "hello projection world" in read.body.lower()
                # The read enricher surfaces projection status in meta.
                assert read.meta.get("projection", {}).get("status") == "done"
        finally:
            server.should_exit = True
            await serve_task

    asyncio.run(scenario())

    row = history.last("project-attachment")
    assert row is not None
    assert row.status == "success", row.error
    history.close()
