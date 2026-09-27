"""Agent-surface bearer token: mint-once, stable, and a gate that refuses without it.

The shared local server binds loopback TCP, which (unlike a 0700 UDS) any same-host
process can dial — so the agent surface is gated by a static per-instance token. It
is minted once to a 0600 file under the instance's derived root and reused across
restarts, so the ``.mcp.json`` recipe (``${A2KAY_TOKEN}``) survives a server bounce.
"""

from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING, Any

from a2kay.core.layout import VaultLayout
from a2kay.transport.server_token import SERVER_TOKEN_HEADER, ServerTokenMiddleware, resolve_server_token

if TYPE_CHECKING:
    from collections.abc import MutableMapping
    from pathlib import Path


def _layout(tmp_path: Path) -> VaultLayout:
    return VaultLayout.resolve("default", tmp_path / "vault", tmp_path / "config")


def test_token_is_minted_once_and_stable(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    first = resolve_server_token(layout)
    assert first  # a non-empty secret
    assert resolve_server_token(layout) == first  # reused across calls (survives a restart)


def test_token_file_is_0600(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    resolve_server_token(layout)
    path = layout.derived_root / "agent.token"
    assert path.exists()
    assert (path.stat().st_mode & 0o777) == 0o600  # owner-only


class _Recorder:
    """A trivial ASGI app that records whether it was reached."""

    def __init__(self) -> None:
        self.reached = False

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        self.reached = True
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})


async def _drive(mw: ServerTokenMiddleware, headers: list[tuple[bytes, bytes]]) -> int:
    """Run one HTTP request through the middleware; return the response status."""
    status = {"code": 0}

    async def receive() -> MutableMapping[str, object]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(msg: MutableMapping[str, object]) -> None:
        if msg["type"] == "http.response.start":
            status["code"] = int(str(msg["status"]))

    await mw({"type": "http", "headers": headers}, receive, send)
    return status["code"]


def test_gate_passes_correct_token_and_refuses_otherwise(tmp_path: Path) -> None:

    token = resolve_server_token(_layout(tmp_path))
    header = SERVER_TOKEN_HEADER.lower().encode()

    good = _Recorder()
    mw = ServerTokenMiddleware(good, token)
    assert asyncio.run(_drive(mw, [(header, token.encode())])) == 200
    assert good.reached

    bad = _Recorder()
    mw = ServerTokenMiddleware(bad, token)
    assert asyncio.run(_drive(mw, [(header, b"wrong")])) == 401
    assert not bad.reached

    missing = _Recorder()
    mw = ServerTokenMiddleware(missing, token)
    assert asyncio.run(_drive(mw, [])) == 401
    assert not missing.reached


def test_gate_passes_lifespan_scope_through(tmp_path: Path) -> None:

    token = resolve_server_token(_layout(tmp_path))
    inner = _Recorder()
    mw = ServerTokenMiddleware(inner, token)

    async def receive() -> MutableMapping[str, object]:
        return {"type": "lifespan.startup"}

    async def send(_msg: MutableMapping[str, object]) -> None:
        return None

    asyncio.run(mw({"type": "lifespan"}, receive, send))
    assert inner.reached  # non-http scopes bypass the gate so the app's lifecycle still runs


def test_deny_body_is_json(tmp_path: Path) -> None:

    token = resolve_server_token(_layout(tmp_path))
    mw = ServerTokenMiddleware(_Recorder(), token)
    bodies: list[bytes] = []

    async def receive() -> MutableMapping[str, object]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(msg: MutableMapping[str, object]) -> None:
        if msg["type"] == "http.response.body":
            body = msg["body"]
            assert isinstance(body, bytes)
            bodies.append(body)

    asyncio.run(mw({"type": "http", "headers": []}, receive, send))
    assert json.loads(b"".join(bodies).decode())["error"]  # a legible JSON error
