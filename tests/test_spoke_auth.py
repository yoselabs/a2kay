"""Lease-token gate on the internal spoke (sunset Phase 5).

a2kit's internal spoke authenticated first-party callers with ``TokenAuth`` over
a2kay's :class:`LeaseRegistry`; this re-homes that policy as a plain ASGI
middleware wrapping the internal FastMCP app. The registry is unchanged — the
runner still mints on spawn and revokes on exit — so the pinned behavior is:
missing token → 401, live lease → pass through, revoked lease → 401. Driven
in-memory via ``httpx.ASGITransport`` against a trivial inner app.
"""

from __future__ import annotations

import asyncio

import httpx

from a2kay.core.leases import LeaseRegistry
from a2kay.mcp.spoke_auth import SPOKE_TOKEN_HEADER, LeaseTokenMiddleware


async def _ok_app(scope: dict, receive: object, send: object) -> None:
    """Trivial inner ASGI app: 200 for any http request."""
    assert scope["type"] == "http"
    await send({"type": "http.response.start", "status": 200, "headers": []})  # type: ignore[operator]
    await send({"type": "http.response.body", "body": b"ok"})  # type: ignore[operator]


def _status(app: object, headers: dict[str, str]) -> int:
    async def _call() -> int:
        transport = httpx.ASGITransport(app=app)  # type: ignore[arg-type]
        async with httpx.AsyncClient(transport=transport, base_url="http://spoke") as client:
            resp = await client.post("/mcp/", headers=headers, json={})
            return resp.status_code

    return asyncio.run(_call())


def test_missing_token_is_401() -> None:
    app = LeaseTokenMiddleware(_ok_app, LeaseRegistry())
    assert _status(app, headers={}) == 401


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


def test_unknown_token_is_401() -> None:
    app = LeaseTokenMiddleware(_ok_app, LeaseRegistry())
    assert _status(app, headers={SPOKE_TOKEN_HEADER: "not-a-real-token"}) == 401
