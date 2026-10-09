"""Agent-surface bearer token — the static gate on the shared local server (owner bridge §6).

The always-on server binds loopback TCP so many Claude Code sessions can attach to one
process (one owner of the stores). Loopback is reachable by any same-host process, so — unlike
the job spoke's per-lease token (:mod:`a2kay.transport.spoke_auth`) or a 0700 UDS's unix perms — the
agent surface needs its own secret. This mints a **stable** per-instance token to a 0600
file under the instance's derived root and reuses it across restarts, so the ``.mcp.json``
recipe can reference ``${A2KAY_TOKEN}`` once and survive a server bounce. ``host_origin_protection``
(on by default for the agent ``http_app``) is the second gate — a DNS-rebound browser tab
still cannot drive verbs. Real remote ⇒ TLS/tailnet + this token (follow-on T1).
"""

from __future__ import annotations

import json
import secrets
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

    from a2kay.core.layout import VaultLayout
    from a2kay.transport.asgi import ASGIApp, Receive, Scope, Send

# Same header the spoke uses (:data:`a2kay.transport.spoke_auth.SPOKE_TOKEN_HEADER`) — one auth
# channel across a2kay's surfaces keeps the recipe simple. The surfaces are distinct
# servers/ports, so sharing the header name is not sharing the secret.
SERVER_TOKEN_HEADER = "X-A2kay-Token"  # noqa: S105 — the header's NAME, not a secret
_HEADER_BYTES = SERVER_TOKEN_HEADER.lower().encode()
#: Who is behind ``a2kay bridge``: the bridge opens a fresh server session per request and
#: names itself after the MCP library, so without these every bridged write was ``mcp:mcp``
#: and one agent's writes could not be told from another's (bridge-names-its-session).
BRIDGE_SESSION_HEADER = "X-A2kay-Session"
BRIDGE_CLIENT_HEADER = "X-A2kay-Client"


def _token_path(layout: VaultLayout) -> Path:
    """The 0600 secret file for this instance's agent token."""
    return layout.derived_root / "agent.token"


def resolve_server_token(layout: VaultLayout) -> str:
    """This instance's agent token — minted once to a 0600 file, then reused.

    Stable across server restarts so a static ``.mcp.json`` recipe keeps working.
    """
    return _resolve_secret(_token_path(layout))


def resolve_cli_token(layout: VaultLayout) -> str:
    """This instance's CLI token, which gates the server's CLI endpoint (cli-through-the-server).

    Separate from the agent token: that one sits in every client's MCP config, and the CLI
    endpoint carries every operator verb (ontology, constitution, export, trust) at full
    visibility. Minted and reused like the agent token.
    """
    return _resolve_secret(layout.derived_root / "cli.token")


def _resolve_secret(path: Path) -> str:
    """The secret in ``path``; minted to a new 0600 file (and its folder) when there is none."""
    if path.exists():
        existing = path.read_text(encoding="utf-8").strip()
        if existing:
            return existing
    token = secrets.token_urlsafe(32)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Create 0600 up front so the secret is never briefly world-readable.
    path.touch(mode=0o600, exist_ok=True)
    path.chmod(0o600)
    path.write_text(token, encoding="utf-8")
    return token


class ServerTokenMiddleware:
    """ASGI middleware: gate every HTTP request on the static agent token.

    Reads :data:`SERVER_TOKEN_HEADER` and constant-time-compares it to the
    server's token. Missing / wrong → a 401 JSON body. Non-HTTP scopes
    (``lifespan``, ``websocket``) pass straight through so the wrapped app's own
    lifecycle (the serve lifespan that binds the spoke + services) still runs.
    """

    def __init__(self, app: ASGIApp, token: str) -> None:
        self._app = app
        self._token = token

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        raw_headers = cast("Iterable[tuple[bytes, bytes]]", scope.get("headers") or ())
        provided = dict(raw_headers).get(_HEADER_BYTES)
        if not isinstance(provided, bytes) or not secrets.compare_digest(provided.decode(errors="ignore"), self._token):
            await self._deny(send)
            return
        await self._app(scope, receive, send)

    @staticmethod
    async def _deny(send: Send) -> None:
        body = json.dumps({"error": "missing or invalid a2kay server token"}).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 401,
                "headers": [(b"content-type", b"application/json")],
            }
        )
        await send({"type": "http.response.body", "body": body})


__all__ = ["SERVER_TOKEN_HEADER", "ServerTokenMiddleware", "resolve_cli_token", "resolve_server_token"]
