"""client-bridge: `a2kay token --header-json` and `a2kay bridge`, driven as the clients run them.

Claude Code runs `token --header-json` as its header helper; Claude Desktop starts `bridge` as a
stdio program. Both are exercised as real subprocesses of `python -m a2kay`, against a real
token-gated server for the relay.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from typing import TYPE_CHECKING

import pytest
from fastmcp import Client
from fastmcp.client.transports import StdioTransport, StreamableHttpTransport

from a2kay.owner import bridge
from a2kay.serve import build_agent_http_app, build_serve_server
from a2kay.transport.endpoint import serve_mcp
from a2kay.transport.server_token import SERVER_TOKEN_HEADER, resolve_server_token
from tests._helpers import structured
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

_INSTANCE = "bridgetest"  # its login-item label is never loaded, so nothing real is started


def _env(config: Path) -> dict[str, str]:
    return {**os.environ, "A2KAY_CONFIG_HOME": str(config)}


def test_token_header_json_prints_the_instances_header(tmp_path: Path) -> None:
    c = init_and_build(_INSTANCE, vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    token = resolve_server_token(c.layout)
    c.close()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    out = subprocess.run(
        [sys.executable, "-m", "a2kay", "token", "--header-json", "--instance", _INSTANCE],
        cwd=elsewhere,
        env=_env(tmp_path / "config"),
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert json.loads(out) == {SERVER_TOKEN_HEADER: token}


@pytest.mark.net
def test_a_stdio_client_uses_the_server_through_the_bridge(tmp_path: Path) -> None:
    c = init_and_build(_INSTANCE, vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    token = resolve_server_token(c.layout)
    server = build_serve_server(c, transport="http", enable_spoke=False)

    async def scenario() -> None:
        async with serve_mcp(build_agent_http_app(server, token)) as url:
            port = url.split(":")[2].split("/")[0]
            async with Client(StreamableHttpTransport(url, headers={SERVER_TOKEN_HEADER: token})) as direct:
                made = await direct.call_tool(
                    "entity_create", {"type": "project", "id": "701", "slug": "p-701", "frontmatter": {"title": "Relayed"}}
                )
                assert not made.is_error, made.content
            transport = StdioTransport(
                command=sys.executable,
                args=["-m", "a2kay", "bridge", "--instance", _INSTANCE, "--port", port, "--wait", "5"],
                cwd=str(tmp_path),
                env=_env(tmp_path / "config"),
            )
            async with Client(transport) as relayed:
                names = {t.name for t in await relayed.list_tools()}
                assert {"entity_read", "entity_create", "search"} <= names
                read = await relayed.call_tool("entity_read", {"type": "project", "id": "701"})
                assert structured(read)["id"] == "701"

    asyncio.run(scenario())
    c.close()


def test_the_bridge_exits_with_the_fix_when_no_server_and_no_login_item(tmp_path: Path) -> None:
    c = init_and_build(_INSTANCE, vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    c.close()
    done = subprocess.run(
        [sys.executable, "-m", "a2kay", "bridge", "--instance", _INSTANCE, "--port", "1", "--wait", "1"],
        cwd=tmp_path,
        env=_env(tmp_path / "config"),
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        timeout=60,
        check=False,
    )
    assert done.returncode != 0
    assert done.stdout == ""  # stdout is the protocol channel
    assert "a2kay owner-login-item install" in done.stderr


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def test_ensure_up_starts_a_loaded_login_item_and_waits_for_the_server() -> None:
    clock = _Clock()
    started: list[str] = []
    answers = iter([False, False, False, True])

    up = bridge.ensure_up(
        probe=lambda: next(answers),
        loaded=lambda: True,
        start=lambda: started.append("kickstart"),
        wait=30,
        time=clock.time,
        sleep=clock.sleep,
    )
    assert up is True
    assert started == ["kickstart"]


def test_ensure_up_never_starts_what_launchd_does_not_have() -> None:
    clock = _Clock()
    started: list[str] = []
    up = bridge.ensure_up(
        probe=lambda: False,
        loaded=lambda: False,
        start=lambda: started.append("kickstart"),
        wait=30,
        time=clock.time,
        sleep=clock.sleep,
    )
    assert up is False
    assert started == []


def test_ensure_up_gives_up_after_the_wait() -> None:
    clock = _Clock()
    up = bridge.ensure_up(probe=lambda: False, loaded=lambda: True, start=lambda: None, wait=10, time=clock.time, sleep=clock.sleep)
    assert up is False
    assert clock.now >= 10


def test_ensure_up_does_nothing_when_the_server_answers() -> None:
    started: list[str] = []
    up = bridge.ensure_up(probe=lambda: True, loaded=lambda: True, start=lambda: started.append("x"), wait=10)
    assert up is True
    assert started == []
