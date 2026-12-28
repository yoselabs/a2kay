from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import httpx

from a2kay.core.writes.leases import LeaseRegistry
from a2kay.transport.spoke_auth import SPOKE_TOKEN_HEADER, LeaseTokenMiddleware

if TYPE_CHECKING:
    from asgi_gate import Receive, Scope, Send


async def _ok_app(scope: Scope, receive: Receive, send: Send) -> None:
    del receive
    assert scope["type"] == "http"
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"ok"})


def _status(app: object, headers: dict[str, str]) -> int:
    async def _call() -> int:
        transport = httpx.ASGITransport(app=app)  # type: ignore[arg-type]
        async with httpx.AsyncClient(transport=transport, base_url="http://spoke") as client:
            resp = await client.post("/mcp/", headers=headers, json={})
            return resp.status_code

    return asyncio.run(_call())


def test_live_lease_passes_through() -> None:
    registry = LeaseRegistry()
    token = registry.mint(scopes={"jobs"}, subject="job:x")
    app = LeaseTokenMiddleware(_ok_app, registry)
    assert _status(app, headers={SPOKE_TOKEN_HEADER: token}) == 200


def test_revoked_lease_is_401() -> None:
    registry = LeaseRegistry()
    token = registry.mint(scopes={"jobs"}, subject="job:x")
    registry.revoke(token)
    app = LeaseTokenMiddleware(_ok_app, registry)
    assert _status(app, headers={SPOKE_TOKEN_HEADER: token}) == 401
