"""The guard in front of the owner API and the UI (a2kay-qh19): who may reach them by ``Host``, ``Origin`` and ``Sec-Fetch-Site``.

The scenario in ``read_the_vault_over_the_owner_api.feature`` drives it over a real server; this is its table."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import pytest

from a2kay.transport.owner_guard import OwnerGuard

if TYPE_CHECKING:
    from collections.abc import MutableMapping


async def _inner(scope: Any, receive: Any, send: Any) -> None:
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"inner"})


def _status(headers: dict[str, str], *, hosts: tuple[str, ...] = (), path: str = "/api/entity_read") -> int:
    sent: list[MutableMapping[str, Any]] = []

    async def receive() -> MutableMapping[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: MutableMapping[str, Any]) -> None:
        sent.append(message)

    scope = {
        "type": "http",
        "method": "POST",
        "path": path,
        "scheme": "http",
        "server": ("127.0.0.1", 7842),
        "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
    }
    asyncio.run(OwnerGuard(_inner, hosts)(scope, receive, send))
    return int(sent[0]["status"])


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({"host": "127.0.0.1:7842"}, 200),
        ({"host": "localhost:7842"}, 200),
        ({"host": "[::1]:7842"}, 200),
        ({"host": "localhost:7842", "origin": "http://localhost:7842", "sec-fetch-site": "same-origin"}, 200),
        ({"host": "localhost:7842", "sec-fetch-site": "none"}, 200),
        ({"host": "rebind.example"}, 421),
        ({"host": "rebind.example:7842", "origin": "http://rebind.example:7842"}, 421),
        ({"host": "localhost:7842", "origin": "https://evil.example"}, 403),
        ({"host": "localhost:7842", "sec-fetch-site": "cross-site"}, 403),
        ({"host": "localhost:7842", "sec-fetch-site": "same-site"}, 403),
        ({}, 421),
    ],
    ids=[
        "ip",
        "localhost",
        "ip6",
        "browser-on-its-own-page",
        "address-bar",
        "rebound-host",
        "rebound-host-and-origin",
        "foreign-origin",
        "cross-site",
        "same-site-other-port",
        "no-host",
    ],
)
def test_the_guard_answers_only_the_owners_own_browser_and_scripts(headers: dict[str, str], status: int) -> None:
    assert _status(headers) == status


def test_a_name_the_operator_lists_is_answered_too() -> None:
    assert _status({"host": "kay-box:7842"}) == 421
    assert _status({"host": "kay-box:7842"}, hosts=("kay-box",)) == 200


def test_the_ui_is_guarded_like_the_api() -> None:
    assert _status({"host": "rebind.example"}, path="/ui/") == 421
    assert _status({"host": "localhost:7842"}, path="/ui/") == 200
