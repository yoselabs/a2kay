"""The guard in front of every surface on the server's port: a page from elsewhere is refused.

The owner API (``/api/<verb>``) and the UI (``/ui/``) answer ahead of the MCP app, so the MCP
app's own Host/Origin protection never sees them; nothing else gates them (no token, ADR 0066,
ADR 0078). Without this a DNS-rebound page reads the vault: its ``Host`` is its own name and its
fetches are same-origin to that name (a2kay-qh19).

One rule for the whole port, the one the MCP app already uses (fastmcp's
:class:`~fastmcp.server.http.HostOriginGuardMiddleware`, strict):

- ``Host`` must be loopback, the address the server is bound to (not a wildcard), or a name
  ``A2KAY_ALLOWED_HOSTS`` lists; else 421.
- ``Origin``, when a browser sends one, must be the request's own origin or loopback to
  loopback; else 403.
- ``Sec-Fetch-Site: cross-site`` is refused, 403: a page on another site cannot even make the
  call it cannot read the reply of. A link from another site to the UI is refused too; the
  owner reaches it from the address bar, a bookmark or the menu bar (``none``).

A caller that is not a browser sends whatever headers it likes, so this stops pages, not
programs: who may reach the port at all is the bind and the network in front of it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastmcp.server.http import HostOriginGuardMiddleware

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, MutableMapping, Sequence

    type Scope = MutableMapping[str, Any]
    type Message = MutableMapping[str, Any]
    type Receive = Callable[[], Awaitable[Message]]
    type Send = Callable[[Message], Awaitable[None]]
    type ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]


class BrowserGuard:
    """ASGI wrapper refusing a request from a page elsewhere; non-HTTP scopes pass through."""

    def __init__(self, app: ASGIApp, allowed_hosts: Sequence[str]) -> None:
        self._hosts = HostOriginGuardMiddleware(app, allowed_hosts=list(allowed_hosts), mode="strict")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and _cross_site(scope):
            body = b"Forbidden cross-site request"
            headers = [(b"content-type", b"text/plain; charset=utf-8"), (b"content-length", str(len(body)).encode())]
            await send({"type": "http.response.start", "status": 403, "headers": headers})
            await send({"type": "http.response.body", "body": body})
            return
        await self._hosts(scope, receive, send)


def _cross_site(scope: Scope) -> bool:
    return any(name.lower() == b"sec-fetch-site" and value.strip().lower() == b"cross-site" for name, value in scope.get("headers", ()))


__all__ = ["BrowserGuard"]
