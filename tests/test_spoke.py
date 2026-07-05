"""e2e: a2kay's first-party jobs reach verbs over a2kit 0.44's internal spoke.

Mirrors a2kit's own ``test_internal_spoke`` but against the fully-wired a2kay
app: a leased caller writes through `entity_create` over a `0600` UDS, and a
later `entity_read` over the same socket sees the write — one shared store
handle. A tokenless call is rejected (the spoke is not the public edge).

Covers the `job-spoke` capability's spoke scenarios. a2kay uses `asyncio.run`
(no pytest-asyncio), so the whole server lifecycle runs inside one event loop.
"""

from __future__ import annotations

import asyncio
import stat
from pathlib import Path
from typing import Any

import httpx
import uvicorn
from a2kit.packages.http import build_http_app
from a2kit.packages.serve import _make_uds_socket
from a2kit.runtime import build

from a2kay.app import app_from_components, build_components


def _build(tmp_path: Path) -> tuple[Any, Any]:
    """Build a2kay components + app over a throwaway vault; return (app, components)."""
    c = build_components(
        "spoke-test",
        vault_root=tmp_path / "vault",
        config_root=tmp_path / "config",
    )
    return app_from_components(c), c


def test_leased_job_writes_and_reads_over_the_spoke(tmp_path: Path, monkeypatch: Any) -> None:
    app, components = _build(tmp_path)
    token = components.leases.mint(scopes={"jobs"}, subject="job:test")
    runtime = build(app)

    # AF_UNIX paths are length-capped on macOS (bind AND connect); use a short
    # relative name from inside the tmp dir for both sides.
    monkeypatch.chdir(tmp_path)
    uds = "spoke.sock"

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

                # Socket node is owner-only.
                assert stat.S_IMODE(Path(uds).stat().st_mode) == 0o600

                transport = httpx.AsyncHTTPTransport(uds=uds)
                async with httpx.AsyncClient(transport=transport, base_url="http://spoke") as cl:
                    # No token → 401; the public OAuth/API-key path is never consulted.
                    denied = await cl.post("/entity_create", json={"entity_type": "project", "id": "200", "slug": "spoke"})
                    assert denied.status_code == 401

                    # Valid lease → dispatch with the lease's scoped Principal.
                    hdr = {"X-A2kit-Token": token}
                    wrote = await cl.post(
                        "/entity_create",
                        headers=hdr,
                        json={"entity_type": "project", "id": "200", "slug": "spoke", "frontmatter": {"title": "Spoke"}},
                    )
                    assert wrote.status_code == 200, wrote.text

                    # A read over the spoke reflects the write — one shared store handle.
                    read = await cl.post("/entity_read", headers=hdr, json={"entity_type": "project", "id": "200"})
                    assert read.status_code == 200, read.text
                    assert read.json()["id"] == "200"
        finally:
            server.should_exit = True
            await serve_task

    asyncio.run(scenario())


def test_revoked_lease_is_rejected_over_the_spoke(tmp_path: Path, monkeypatch: Any) -> None:
    app, components = _build(tmp_path)
    token = components.leases.mint(scopes={"jobs"}, subject="job:revoke")
    components.leases.revoke(token)
    runtime = build(app)

    monkeypatch.chdir(tmp_path)
    uds = "spoke.sock"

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
                assert server.started

                transport = httpx.AsyncHTTPTransport(uds=uds)
                async with httpx.AsyncClient(transport=transport, base_url="http://spoke") as cl:
                    resp = await cl.post(
                        "/entity_read",
                        headers={"X-A2kit-Token": token},
                        json={"entity_type": "project", "id": "1"},
                    )
                    assert resp.status_code == 401  # revoked → next call fails
        finally:
            server.should_exit = True
            await serve_task

    asyncio.run(scenario())
