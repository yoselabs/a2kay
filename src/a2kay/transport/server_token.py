"""Agent-surface bearer token — the static gate on the shared local server (owner bridge §6).

The gate and the mint-once file are the shelf's ``asgi-token-gate``; a2kay names the
header, the file's place and the refusal.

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

from typing import TYPE_CHECKING

from asgi_token_gate import StaticTokenGate, stable_token

if TYPE_CHECKING:
    from pathlib import Path

    from asgi_token_gate import ASGIApp

    from a2kay.core.layout import VaultLayout

# Same header the spoke uses (:data:`a2kay.transport.spoke_auth.SPOKE_TOKEN_HEADER`) — one auth
# channel across a2kay's surfaces keeps the recipe simple. The surfaces are distinct
# servers/ports, so sharing the header name is not sharing the secret.
SERVER_TOKEN_HEADER = "X-A2kay-Token"  # noqa: S105 — the header's NAME, not a secret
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
    return stable_token(_token_path(layout))


def resolve_cli_token(layout: VaultLayout) -> str:
    """This instance's CLI token, which gates the server's CLI endpoint (cli-through-the-server).

    Separate from the agent token: that one sits in every client's MCP config, and the CLI
    endpoint carries every operator verb (ontology, constitution, export, trust) at full
    visibility. Minted and reused like the agent token.
    """
    return stable_token(layout.derived_root / "cli.token")


class ServerTokenMiddleware(StaticTokenGate):
    """Gate every HTTP request on the static agent token (constant-time); else 401 JSON.

    Non-HTTP scopes (``lifespan``, ``websocket``) pass straight through so the wrapped
    app's own lifecycle (the serve lifespan that binds the spoke + services) still runs.
    """

    def __init__(self, app: ASGIApp, token: str) -> None:
        super().__init__(app, token, header=SERVER_TOKEN_HEADER, deny_message="missing or invalid a2kay server token")


__all__ = ["SERVER_TOKEN_HEADER", "ServerTokenMiddleware", "resolve_cli_token", "resolve_server_token"]
