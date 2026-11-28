"""Lease-token gate for the internal spoke — a2kay policy over the shelf's ``asgi-token-gate``.

The internal spoke authenticates first-party callers against a2kay's
:class:`~a2kay.core.leases.LeaseRegistry`, as a plain ASGI middleware wrapping the
internal FastMCP app (:func:`a2kay.mcp.server.build_internal_server`).

The token is a **lease**, not a static secret: resolution is per-request against the live
set, so revoking a lease when a job exits fails that job's very next call — instant,
TTL-free (ADR-0029). The 0700-dir/0600-node UDS already restricts callers to same-uid
processes; this is the second gate, and the one that scopes a job to its lease.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from asgi_token_gate import LeaseTokenGate

if TYPE_CHECKING:
    from asgi_token_gate import ASGIApp

    from a2kay.core.leases import LeaseRegistry

# The per-instance spoke token header.
SPOKE_TOKEN_HEADER = "X-A2kay-Token"  # noqa: S105 — the header's NAME, not a secret


class LeaseTokenMiddleware(LeaseTokenGate):
    """Gate every http request on a live lease token from ``registry``; else 401 JSON.

    Non-http scopes (``lifespan``, ``websocket``) pass straight through.
    """

    def __init__(self, app: ASGIApp, registry: LeaseRegistry) -> None:
        super().__init__(app, registry, header=SPOKE_TOKEN_HEADER, deny_message="missing or invalid lease token")


__all__ = ["SPOKE_TOKEN_HEADER", "LeaseTokenMiddleware"]
