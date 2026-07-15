"""Lease-token gate for the internal spoke — a2kay policy (sunset Phase 5).

a2kit's internal spoke authenticated first-party callers with its ``TokenAuth``
over a2kay's :class:`~a2kay.core.leases.LeaseRegistry`. Severing ``a2kit.spoke``
re-homes that policy here as a plain ASGI middleware wrapping the internal
FastMCP app (:func:`a2kay.fastmcp_server.build_internal_server`).

Why a2kay owns this (not the ``uds-transport`` shelf): the token is a **lease**,
not a static secret. Resolution is per-request against the live set, so revoking
a lease when a job exits fails that job's very next call — instant, TTL-free
(ADR-0029). The 0700-dir/0600-node UDS already restricts callers to same-uid
processes; this is the second gate, and the one that scopes a job to its lease.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Iterable, MutableMapping

    from a2kay.core.leases import LeaseRegistry

    Scope = MutableMapping[str, object]
    Receive = Callable[[], Awaitable[MutableMapping[str, object]]]
    Send = Callable[[MutableMapping[str, object]], Awaitable[None]]
    ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

# Renamed from a2kit's ``X-A2kit-Token`` (sunset: the spoke is a2kay's now).
SPOKE_TOKEN_HEADER = "X-A2kay-Token"
_HEADER_BYTES = SPOKE_TOKEN_HEADER.lower().encode()


class LeaseTokenMiddleware:
    """ASGI middleware: gate every http request on a live lease token.

    Reads the :data:`SPOKE_TOKEN_HEADER` header, resolves it against the
    ``registry``, and passes through only when it maps to a live
    :class:`~a2kay.core.leases.Principal`. Missing / unknown / revoked → a 401
    JSON body. Non-http scopes (``lifespan``, ``websocket``) pass straight
    through so the wrapped app's own lifecycle still runs.
    """

    def __init__(self, app: ASGIApp, registry: LeaseRegistry) -> None:
        self._app = app
        self._registry = registry

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        raw_headers = cast("Iterable[tuple[bytes, bytes]]", scope.get("headers") or ())
        headers = dict(raw_headers)
        token_raw = headers.get(_HEADER_BYTES)
        token = token_raw.decode() if isinstance(token_raw, bytes) else None
        if token is None or self._registry.resolve(token) is None:
            await self._deny(send)
            return
        await self._app(scope, receive, send)

    @staticmethod
    async def _deny(send: Send) -> None:
        body = json.dumps({"error": "missing or invalid lease token"}).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 401,
                "headers": [(b"content-type", b"application/json")],
            }
        )
        await send({"type": "http.response.body", "body": body})


__all__ = ["SPOKE_TOKEN_HEADER", "LeaseTokenMiddleware"]
