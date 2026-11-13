"""The owner API's wrapper: routing, method and body rules (ADR 0078). The verbs behind it are
the use-case scenario `read_the_vault_over_the_owner_api.feature`."""

from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING, Any

import pytest

from a2kay.transport.owner_api import MAX_BODY, OwnerApi

if TYPE_CHECKING:
    from collections.abc import MutableMapping


async def _call(name: str, arguments: dict[str, Any]) -> tuple[bool, Any]:
    return False, {"verb": name, "arguments": arguments}


async def _inner(scope: Any, receive: Any, send: Any) -> None:
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"inner"})


def _request(path: str, method: str = "POST", body: bytes = b"") -> tuple[int, bytes]:
    sent: list[MutableMapping[str, Any]] = []

    async def receive() -> MutableMapping[str, Any]:
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message: MutableMapping[str, Any]) -> None:
        sent.append(message)

    app = OwnerApi(_inner, _call, ["entity_read"])
    asyncio.run(app({"type": "http", "path": path, "method": method}, receive, send))
    return sent[0]["status"], sent[1]["body"]


@pytest.mark.parametrize(
    ("path", "method", "body", "status"),
    [
        ("/api/entity_read", "POST", b'{"ref": "project/7"}', 200),
        ("/api/entity_read", "POST", b"", 200),
        ("/api/entity_read", "GET", b"", 405),
        ("/api/entity_create", "POST", b"{}", 404),
        ("/api/", "POST", b"{}", 404),
        ("/api/entity_read", "POST", b"[1]", 400),
        ("/api/entity_read", "POST", b"not json", 400),
        ("/api/entity_read", "POST", b"x" * (MAX_BODY + 1), 400),
        ("/mcp/", "POST", b"{}", 200),
    ],
)
def test_the_wrapper_routes_and_refuses(path: str, method: str, body: bytes, status: int) -> None:
    got, reply = _request(path, method, body)
    assert got == status
    if path == "/mcp/":
        assert reply == b"inner"  # not the API's: the wrapped app answers
    elif status == 200:
        assert json.loads(reply)["verb"] == "entity_read"


def test_a_sensitive_argument_never_reaches_the_verb() -> None:
    """a2kay-qh19: the owner's consent grants ``sensitive: private`` with no prompt, so the API must not forward it from a page."""
    seen: list[dict[str, Any]] = []

    async def call(name: str, arguments: dict[str, Any]) -> tuple[bool, Any]:
        seen.append(arguments)
        return False, {}

    async def receive() -> MutableMapping[str, Any]:
        body = b'{"ref": "person/robin", "sensitive": {"level": "private", "reason": "x"}}'
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message: MutableMapping[str, Any]) -> None:
        pass

    app = OwnerApi(_inner, call, ["entity_read"])
    asyncio.run(app({"type": "http", "path": "/api/entity_read", "method": "POST"}, receive, send))
    assert seen == [{"ref": "person/robin"}]
