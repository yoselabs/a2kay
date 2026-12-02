"""The owner API's router: one local HTTP/JSON surface over the read verbs (ADR 0078).

The routes themselves are mcp-http's (shelf ADR 0037): a flat read is ``GET /v1/<verb>?...`` with an ETag from the vault
revision and a 304, every other read is ``POST /v1/<verb>`` with the arguments as a JSON object, a failure is
``application/problem+json``, and ``GET /openapi.json`` is the document the UI's types are generated from. This module only
decides which of two mounted apps answers a path, and passes every other request on to the wrapped ``app``.

It takes no token (ADR 0078); a page from elsewhere is refused by :class:`~a2kay.transport.browser_guard.BrowserGuard` in
front of it, and who may reach the port at all is the deployment's call. Building the verbs behind it:
:func:`a2kay.mcp.server.owner_api`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Collection, MutableMapping

    type Scope = MutableMapping[str, Any]
    type Message = MutableMapping[str, Any]
    type Receive = Callable[[], Awaitable[Message]]
    type Send = Callable[[Message], Awaitable[None]]
    type ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

#: Where the surface lives on the server's port.
API_PREFIX = "/v1/"
SPEC_PATH = "/openapi.json"


class OwnerApi:
    """ASGI router: ``/v1/<verb>`` goes to ``live`` for a verb of the running server, else to ``vault``; the document is ``spec``."""

    def __init__(self, app: ASGIApp, vault: ASGIApp, live: ASGIApp, *, spec: bytes, live_verbs: Collection[str]) -> None:
        self._app = app
        self._vault = vault
        self._live = live
        self._spec = spec
        self._live_verbs = frozenset(live_verbs)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = str(scope.get("path", ""))
        if scope["type"] != "http" or not (path.startswith(API_PREFIX) or path == SPEC_PATH):
            await self._app(scope, receive, send)
        elif path == SPEC_PATH:
            headers = [(b"content-type", b"application/json"), (b"content-length", str(len(self._spec)).encode())]
            await send({"type": "http.response.start", "status": 200, "headers": headers})
            await send({"type": "http.response.body", "body": self._spec})
        else:
            await (self._live if path.removeprefix(API_PREFIX) in self._live_verbs else self._vault)(scope, receive, send)


__all__ = ["API_PREFIX", "SPEC_PATH", "OwnerApi"]
