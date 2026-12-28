from __future__ import annotations

import asyncio
import time
from datetime import timedelta
from typing import TYPE_CHECKING

from mcp_bridge import refused

from a2kay.core.ports import CALL_TIMEOUT_SECONDS
from a2kay.transport.endpoint import connect
from a2kay.transport.version import build_identity, check_attach_version

if TYPE_CHECKING:
    from fastmcp.client.client import CallToolResult

    from a2kay.core.vault.layout import VaultLayout

WAIT_FOR_ENDPOINT = 60.0
CALL_TIMEOUT = timedelta(seconds=CALL_TIMEOUT_SECONDS)
_POLL = 0.5


class ServerStartingError(RuntimeError):
    pass


async def call_server(layout: VaultLayout, name: str, arguments: dict[str, object], *, wait: float = WAIT_FOR_ENDPOINT) -> CallToolResult:
    deadline = time.monotonic() + wait
    while True:
        url = _endpoint_url(layout)
        if url is not None:
            client = connect(url, read_timeout=CALL_TIMEOUT)
            try:
                await client.__aenter__()
            except Exception as exc:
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
