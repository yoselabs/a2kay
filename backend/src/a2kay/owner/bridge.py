from __future__ import annotations

import asyncio
import os
import subprocess
import time as _time
from pathlib import Path
from typing import TYPE_CHECKING

from a2kay.owner import login_item
from a2kay.transport.agent_surface import BRIDGE_CLIENT_HEADER, BRIDGE_SESSION_HEADER
from a2kay.transport.endpoint import connect

if TYPE_CHECKING:
    from collections.abc import Callable

    from fastmcp.server.providers.proxy import FastMCPProxy

DEFAULT_WAIT = 180.0
CALL_WAIT = 60.0
_POLL = 2.0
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


def answers(url: str) -> bool:

    async def handshake() -> None:
        async with connect(url):
            pass

    try:
        asyncio.run(asyncio.wait_for(handshake(), _PROBE_TIMEOUT))
    except Exception:  # noqa: BLE001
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
    pass


def run(*, url: str, instance: str, wait: float = DEFAULT_WAIT) -> None:
    up = ensure_up(
        probe=lambda: answers(url),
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

    build_proxy(url).run(transport="stdio", show_banner=False)


def build_proxy(url: str, *, session: str | None = None, wait: float = CALL_WAIT) -> FastMCPProxy:
    import uuid  # noqa: PLC0415

    from mcp_bridge import build_bridge, downstream_client_name  # noqa: PLC0415

    session = session or uuid.uuid4().hex[:12]

    def headers() -> dict[str, str]:
        sent = {BRIDGE_SESSION_HEADER: session}
        if (name := downstream_client_name()) is not None:
            sent[BRIDGE_CLIENT_HEADER] = name
        return sent

    return build_bridge(url, headers=headers, wait=wait, name="a2kay")


__all__ = ["DEFAULT_WAIT", "ServerUnreachableError", "answers", "build_proxy", "ensure_up", "login_item_loaded", "run", "start_login_item"]
