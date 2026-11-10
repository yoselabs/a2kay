"""The client attach recipe — the exact `.mcp.json` entry to reach the shared server.

Once one long-lived `a2kay serve --transport http` daemon owns the vault, every
other session attaches to it as a pure client. The one thing a human must get right
is the `.mcp.json` entry (url + port + token header) — hand-editing it is the
footgun this retires. This module is the single source of that entry, shared by the
CLI (`a2kay snippet`) and the menu-bar shell's "Copy .mcp.json snippet".

The pure builder inlines whatever token string it is handed, so a caller chooses the
policy: the resolved secret for a zero-friction paste (the menu affordance), or the
literal `${A2KAY_TOKEN}` placeholder for the env-indirection recipe.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from a2kay.core.ports import DEFAULT_PORT
from a2kay.transport.endpoint import LOOPBACK, MCP_PATH
from a2kay.transport.server_token import SERVER_TOKEN_HEADER

if TYPE_CHECKING:
    from a2kay.core.layout import VaultLayout


def server_name(instance: str) -> str:
    """The `mcpServers` key: `a2kay` for the default instance, `a2kay-<instance>` else.

    A distinct key per instance lets two daemons (e.g. `default` + `work`) coexist in
    one `.mcp.json` without one entry overwriting the other.
    """
    return "a2kay" if instance == "default" else f"a2kay-{instance}"


def build_attach_entry(*, instance: str = "default", host: str = LOOPBACK, port: int = DEFAULT_PORT, token: str) -> dict[str, object]:
    """The `mcpServers.<name>` http block a client needs to attach to the shared server.

    Pure and golden-testable — the ``token`` is inlined verbatim. Callers pass either
    the resolved per-instance secret (the "Copy snippet" affordance, so pasting Just
    Works) or the literal ``"${A2KAY_TOKEN}"`` placeholder for the env-var recipe.
    """
    return {
        "mcpServers": {
            server_name(instance): {
                "type": "http",
                "url": f"http://{host}:{port}{MCP_PATH}",
                "headers": {SERVER_TOKEN_HEADER: token},
            }
        }
    }


def mcp_json_snippet(
    *,
    instance: str = "default",
    host: str = LOOPBACK,
    port: int = DEFAULT_PORT,
    token: str | None = None,
    layout: VaultLayout | None = None,
) -> str:
    """A pretty-printed `.mcp.json` snippet to paste — resolves the token when omitted.

    When ``token`` is None the instance's stable 0600 agent token is resolved (minted
    on first use), so the returned snippet is self-contained: the same secret the
    running daemon gates on, inlined and ready to paste with no further edits.
    """
    if token is None:
        from a2kay.core.layout import VaultLayout  # noqa: PLC0415
        from a2kay.transport.server_token import resolve_server_token  # noqa: PLC0415

        layout = layout or VaultLayout.resolve(instance)
        token = resolve_server_token(layout)
    entry = build_attach_entry(instance=instance, host=host, port=port, token=token)
    return json.dumps(entry, indent=2)


__all__ = ["build_attach_entry", "mcp_json_snippet", "server_name"]
