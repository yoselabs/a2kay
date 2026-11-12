"""The guard in front of the owner API and the UI: which Host, Origin and Sec-Fetch-Site it lets
through (a2kay-qh19). The served surfaces behind it are the scenarios of
`read_the_vault_over_the_owner_api.feature`."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import pytest

from a2kay.transport.browser_guard import BrowserGuard

if TYPE_CHECKING:
    from collections.abc import MutableMapping


async def _inner(scope: Any, receive: Any, send: Any) -> None:
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"inner"})


def _status(headers: dict[str, str], *, bound: str = "127.0.0.1", hosts: tuple[str, ...] = ()) -> int:
    sent: list[MutableMapping[str, Any]] = []

    async def receive() -> MutableMapping[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: MutableMapping[str, Any]) -> None:
        sent.append(message)

    scope = {
        "type": "http",
        "scheme": "http",
        "method": "POST",
        "path": "/api/entity_read",
        "server": (bound, 7842),
        "headers": [(k.encode(), v.encode()) for k, v in headers.items()],
    }
    asyncio.run(BrowserGuard(_inner, hosts)(scope, receive, send))
    status: int = sent[0]["status"]
    return status


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({"host": "127.0.0.1:7842"}, 200),
        ({"host": "localhost:7842"}, 200),
        ({"host": "[::1]:7842"}, 200),
        ({"host": "127.0.0.1:7842", "origin": "http://127.0.0.1:7842", "sec-fetch-site": "same-origin"}, 200),
        ({"host": "127.0.0.1:7842", "sec-fetch-site": "none"}, 200),  # typed in the address bar
        ({"host": "evil.example:7842"}, 421),
        ({"host": "evil.example:7842", "origin": "http://evil.example:7842", "sec-fetch-site": "same-origin"}, 421),
        ({}, 421),
        ({"host": "127.0.0.1:7842", "origin": "http://evil.example"}, 403),
        ({"host": "127.0.0.1:7842", "origin": "null"}, 403),
        ({"host": "127.0.0.1:7842", "sec-fetch-site": "cross-site"}, 403),
        ({"host": "127.0.0.1:7842", "sec-fetch-site": "Cross-Site"}, 403),
    ],
)
def test_a_request_from_elsewhere_is_refused(headers: dict[str, str], status: int) -> None:
    assert _status(headers) == status


@pytest.mark.parametrize(
    ("host", "status"),
    [
        ("a2kay:8000", 200),  # a name A2KAY_ALLOWED_HOSTS lists
        ("127.0.0.1:8000", 200),
        ("0.0.0.0:8000", 421),  # the wildcard bind is no name a caller reaches
        ("192.168.1.20:8000", 421),  # a LAN address the operator did not list
    ],
)
def test_a_wildcard_bind_answers_loopback_and_the_listed_names_only(host: str, status: int) -> None:
    assert _status({"host": host}, bound="0.0.0.0", hosts=("a2kay",)) == status  # the container's bind


def test_a_lifespan_passes_through() -> None:
    seen: list[str] = []

    async def inner(scope: Any, receive: Any, send: Any) -> None:
        seen.append(scope["type"])

    async def nothing() -> dict[str, Any]:
        return {}

    async def ignore(_message: Any) -> None:
        return None

    asyncio.run(BrowserGuard(inner, ())({"type": "lifespan"}, nothing, ignore))
    assert seen == ["lifespan"]
