from __future__ import annotations

from typing import TYPE_CHECKING

from asgi_gate import LeaseTokenGate

if TYPE_CHECKING:
    from asgi_gate import ASGIApp

    from a2kay.core.writes.leases import LeaseRegistry

SPOKE_TOKEN_HEADER = "X-A2kay-Token"  # noqa: S105


class LeaseTokenMiddleware(LeaseTokenGate):
    def __init__(self, app: ASGIApp, registry: LeaseRegistry) -> None:
        super().__init__(app, registry, header=SPOKE_TOKEN_HEADER, deny_message="missing or invalid lease token")


__all__ = ["SPOKE_TOKEN_HEADER", "LeaseTokenMiddleware"]
