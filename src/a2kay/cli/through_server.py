"""Call a verb on the server that owns the vault (cli-through-the-server).

While a server owns the vault, the CLI does not open it: it sends the verb to the server's CLI
endpoint, whose URL the server writes to ``cli.url`` once bound, gated by the CLI token. The
server runs the verb as principal ``cli`` and commits what it wrote, so a write never needs the
server stopped (ADR 0044).
"""

from __future__ import annotations

import asyncio
import time
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from mcp_bridge import refused

from a2kay.cli.fast import CALL_TIMEOUT_SECONDS
from a2kay.transport.endpoint import connect
from a2kay.transport.server_token import SERVER_TOKEN_HEADER, resolve_cli_token
from a2kay.transport.version import build_identity, check_attach_version

if TYPE_CHECKING:
    from fastmcp.client.client import CallToolResult

    from a2kay.core.layout import VaultLayout

#: How long a CLI waits for a server that holds the vault but has not opened its CLI endpoint:
#: one starting up indexes the vault first.
WAIT_FOR_ENDPOINT = 60.0
#: How long one verb may run on the server: a cold reindex of a large vault takes minutes.
CALL_TIMEOUT = timedelta(seconds=CALL_TIMEOUT_SECONDS)
_POLL = 0.5


class ServerStartingError(RuntimeError):
    """The server holds the vault but did not open its CLI endpoint in time."""


async def call_server(layout: VaultLayout, name: str, arguments: dict[str, Any], *, wait: float = WAIT_FOR_ENDPOINT) -> CallToolResult:
    """Call verb ``name`` (``<router>_<verb>``) on the server that owns ``layout``'s vault.

    Waits up to ``wait`` seconds for the endpoint to answer; a ``cli.url`` left by a server
    that stopped is read again until the new one replaces it. Raises
    :class:`~a2kay.transport.version.ServerVersionSkewError` when this CLI is newer than the
    server, and :class:`ServerStartingError` when no endpoint answered. A verb's own failure
    comes back as an error result, never raised.
    """
    token = resolve_cli_token(layout)
    deadline = time.monotonic() + wait
    while True:
        url = _endpoint_url(layout)
        if url is not None:
            client = connect(url, headers={SERVER_TOKEN_HEADER: token}, read_timeout=CALL_TIMEOUT)
            try:
                await client.__aenter__()
            except Exception as exc:
                # A refused connection is a server still starting, or a `cli.url` left by
                # one that stopped; anything else is a real failure.
                if not refused(exc):
                    raise
            else:
                try:
                    info = getattr(client.initialize_result, "serverInfo", None)
                    check_attach_version(build_identity(), getattr(info, "version", None))
                    return await client.call_tool(name, arguments, raise_on_error=False, timeout=CALL_TIMEOUT)
                finally:
                    await client.__aexit__(None, None, None)
        if time.monotonic() >= deadline:
            msg = f"the a2kay server holds this vault, but its CLI endpoint did not answer within {wait:.0f} s; it may be starting — retry"
            raise ServerStartingError(msg)
        await asyncio.sleep(_POLL)


def _endpoint_url(layout: VaultLayout) -> str | None:
    try:
        return layout.cli_url_path.read_text(encoding="utf-8").strip() or None
    except FileNotFoundError:
        return None


__all__ = ["CALL_TIMEOUT", "WAIT_FOR_ENDPOINT", "ServerStartingError", "call_server"]
