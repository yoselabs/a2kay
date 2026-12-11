"""The guard in front of the owner API and the UI: which Host, Origin and Sec-Fetch-Site it lets
through (a2kay-qh19). The served surfaces behind it are the scenarios of
`read_the_vault_over_the_owner_api.feature`."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest

from a2kay.transport.browser_guard import browser_guard

if TYPE_CHECKING:
    from starlette.types import Message, Receive, Scope, Send


async def _inner(scope: Scope, receive: Receive, send: Send) -> None:
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"inner"})


def _status(
    headers: dict[str, str], *, bound: str = "127.0.0.1", hosts: tuple[str, ...] = (), method: str = "POST", path: str = "/v1/entity_read"
) -> int:
    sent: list[Message] = []

    async def receive() -> Message:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: Message) -> None:
        sent.append(message)

    scope: dict[str, object] = {
        "type": "http",
        "scheme": "http",
        "method": method,
        "path": path,
        "server": (bound, 7842),
        "headers": [(k.encode(), v.encode()) for k, v in headers.items()],
    }
    asyncio.run(browser_guard(_inner, hosts)(scope, receive, send))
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


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        # behind a TLS proxy the server sees http, the browser's module script sends its page's https origin (a2kay-dz5q)
        ({"host": "a2kay.sol.example", "origin": "https://a2kay.sol.example", "sec-fetch-site": "same-origin"}, 200),
        ({"host": "a2kay.sol.example", "origin": "http://a2kay.sol.example", "sec-fetch-site": "same-origin"}, 200),
        ({"host": "a2kay.sol.example", "origin": "https://evil.example"}, 403),
        ({"host": "a2kay.sol.example", "origin": "https://a2kay.sol.example.evil.example"}, 403),
        ({"host": "a2kay.sol.example", "origin": "https://a2kay.sol.example:8443"}, 403),
        ({"host": "evil.example", "origin": "https://evil.example"}, 421),  # an unlisted name stays refused
    ],
)
def test_a_listed_names_https_origin_is_its_own_behind_a_tls_proxy(headers: dict[str, str], status: int) -> None:
    assert _status(headers, bound="0.0.0.0", hosts=("a2kay.sol.example",), method="GET", path="/ui/app.js") == status


def test_a_lifespan_passes_through() -> None:
    seen: list[str] = []

    async def inner(scope: Scope, receive: Receive, send: Send) -> None:
        seen.append(scope["type"])

    async def nothing() -> Message:
        return {}

    async def ignore(_message: Message) -> None:
        return None

    asyncio.run(browser_guard(inner, ())({"type": "lifespan"}, nothing, ignore))
    assert seen == ["lifespan"]


_NAVIGATE = {"host": "127.0.0.1:7842", "sec-fetch-site": "cross-site", "sec-fetch-mode": "navigate"}


@pytest.mark.parametrize(
    ("method", "path", "headers", "status"),
    [
        # a link clicked on another site (claude.ai on the web or a phone) opens the page and an entity's web link
        ("GET", "/e/doc/q3-notes", _NAVIGATE, 200),
        ("HEAD", "/e/doc/q3-notes", _NAVIGATE, 200),
        ("GET", "/ui/", _NAVIGATE, 200),
        ("GET", "/ui", _NAVIGATE, 200),
        # where the /e/ redirect lands: a redirect keeps the initiator, so it is cross-site too
        ("GET", "/ui/e/doc/q3-notes", _NAVIGATE, 200),
        ("GET", "/ui/kit", _NAVIGATE, 200),
        ("GET", "/", _NAVIGATE, 200),
        # and nothing else: the API and the MCP endpoint stay shut to a page from elsewhere
        ("GET", "/v1/entity_read", _NAVIGATE, 403),
        ("GET", "/mcp", _NAVIGATE, 403),
        ("GET", "/healthz", _NAVIGATE, 403),
        ("GET", "/ui/app.js", _NAVIGATE, 403),  # the page's own script is same-origin; a cross-site navigation to it is no click
        # only a navigation: a script's fetch or an image from another site is refused
        ("GET", "/e/doc/q3-notes", {**_NAVIGATE, "sec-fetch-mode": "cors"}, 403),
        ("GET", "/e/doc/q3-notes", {**_NAVIGATE, "sec-fetch-mode": "no-cors"}, 403),
        ("GET", "/e/doc/q3-notes", {"host": "127.0.0.1:7842", "sec-fetch-site": "cross-site"}, 403),
        ("POST", "/e/doc/q3-notes", _NAVIGATE, 403),
        ("GET", "/e/doc/q3-notes", {**_NAVIGATE, "origin": "http://evil.example"}, 403),
        # the Host rule holds for a navigation too (a2kay-qh19)
        ("GET", "/e/doc/q3-notes", {**_NAVIGATE, "host": "evil.example:7842"}, 421),
    ],
)
def test_a_cross_site_click_reaches_the_web_link_and_the_page_only(method: str, path: str, headers: dict[str, str], status: int) -> None:
    assert _status(headers, method=method, path=path) == status
