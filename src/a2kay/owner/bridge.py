"""The stdio bridge — how a client that can only start a local program reaches the shared server.

Claude Desktop's Chat tab speaks MCP over stdio to a program it starts; it cannot reach an HTTP
address. ``a2kay bridge`` is that program: it serves stdio and forwards every request to the one
long-lived server with the instance's token, so the client sees the server's own tools. It opens
no vault and takes no lock, so every Desktop window and every session may run its own copy.

When the server is down the bridge asks launchd to start the login item and waits for it, so a
user never has to remember to start a2kay first. stdout is the MCP channel: every diagnostic goes
to stderr.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import time as _time
from pathlib import Path
from typing import TYPE_CHECKING

from a2kay.owner import login_item
from a2kay.transport.endpoint import connect
from a2kay.transport.server_token import BRIDGE_CLIENT_HEADER, BRIDGE_SESSION_HEADER, SERVER_TOKEN_HEADER

if TYPE_CHECKING:
    from collections.abc import Callable

    from fastmcp.server.providers.proxy import FastMCPProxy

# A cold start re-indexes the vault: about 100 s on the owner's 6k-entity vault.
DEFAULT_WAIT = 180.0
#: How long one forwarded call waits for a server that refuses connections: a warm restart
#: answers in about 5 s, and a call that fails costs the agent its turn (a2kay-p0h0.5).
CALL_WAIT = 60.0
_POLL = 2.0
#: How long one handshake may take before the server counts as not answering. A refused connection
#: fails at once, so this ceiling only bites a server that accepted and is slow: on a CPU-starved
#: host a handshake (cold-imported client, loaded server) took over the old 10 s, the bridge read
#: that as "no server" and, with no login item, exited -- the client saw "Connection closed" (a2kay-gaci).
_PROBE_TIMEOUT = 60.0


def ensure_up(
    *,
    probe: Callable[[], bool],
    loaded: Callable[[], bool],
    start: Callable[[], object],
    wait: float = DEFAULT_WAIT,
    time: Callable[[], float] = _time.monotonic,
    sleep: Callable[[float], object] = _time.sleep,
) -> bool:
    """True once the server answers. When it does not, start the login item if launchd has it
    loaded and poll for up to ``wait`` seconds; never start anything launchd does not have."""
    if probe():
        return True
    if not loaded():
        return False
    start()
    deadline = time() + wait
    while time() < deadline:
        sleep(_POLL)
        if probe():
            return True
    return False


def answers(url: str, token: str) -> bool:
    """Whether a server answers an MCP handshake at ``url`` with ``token``."""

    async def handshake() -> None:
        async with connect(url, headers={SERVER_TOKEN_HEADER: token}):
            pass

    try:
        asyncio.run(asyncio.wait_for(handshake(), _PROBE_TIMEOUT))
    except Exception:  # noqa: BLE001 — refused, reset, timed out, rejected: all mean "not answering"
        return False
    return True


def _launchctl(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def _agents_dir() -> Path:
    return Path.home() / "Library" / "LaunchAgents"


def login_item_loaded(instance: str) -> bool:
    return login_item.status(instance=instance, agents_dir=_agents_dir(), run_launchctl=_launchctl).loaded


def start_login_item(instance: str) -> None:
    _launchctl(["launchctl", "kickstart", f"gui/{os.getuid()}/{login_item.plist_label(instance)}"])


class ServerUnreachableError(RuntimeError):
    """The bridge could not reach the server, and says what starts it."""


def run(*, url: str, token: str, instance: str, wait: float = DEFAULT_WAIT) -> None:
    """Serve stdio, relaying to the server at ``url``.

    Raises :class:`ServerUnreachableError`, its message naming the fix, when the server does not
    answer; the caller prints it to stderr, because stdout is the MCP channel.
    """
    up = ensure_up(
        probe=lambda: answers(url, token),
        loaded=lambda: login_item_loaded(instance),
        start=lambda: start_login_item(instance),
        wait=wait,
    )
    if not up:
        if login_item_loaded(instance):
            msg = f"the server at {url} did not answer within {wait:.0f}s of starting it; see the menu bar's Open logs"
        else:
            msg = (
                f"no server at {url}, and no login item starts one. Start it with:\n"
                "    a2kay owner-login-item install --vault <your vault folder>"
            )
        raise ServerUnreachableError(msg)

    build_proxy(url, token).run(transport="stdio", show_banner=False)


def build_proxy(url: str, token: str, *, session: str | None = None, wait: float = CALL_WAIT) -> FastMCPProxy:
    """The stdio-facing proxy (shelf ``mcp-bridge``): every request goes to ``url`` as one
    session of one client.

    The proxy opens a fresh server session per request, so the server's session id changes
    on every call. One bridge serves one client, so the bridge names a session of its own
    (``session``, else a new one per process) and the client behind it, by headers the server
    reads as the call's session and client name. A call made while the server restarts waits
    up to ``wait`` seconds for it (a2kay-p0h0.5).
    """
    import uuid  # noqa: PLC0415

    from mcp_bridge import build_bridge, downstream_client_name  # noqa: PLC0415 — only a running bridge pays for it

    session = session or uuid.uuid4().hex[:12]

    def headers() -> dict[str, str]:
        sent = {SERVER_TOKEN_HEADER: token, BRIDGE_SESSION_HEADER: session}
        if (name := downstream_client_name()) is not None:
            sent[BRIDGE_CLIENT_HEADER] = name
        return sent

    return build_bridge(url, headers=headers, wait=wait, name="a2kay")


__all__ = ["DEFAULT_WAIT", "ServerUnreachableError", "answers", "build_proxy", "ensure_up", "login_item_loaded", "run", "start_login_item"]
