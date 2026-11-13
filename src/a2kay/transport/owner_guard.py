"""The guard in front of the owner API and the UI (a2kay-qh19): only the owner's own browser or a script reaches them.

The API answers with no token (ADR 0066, 0078) and the owner's consent grants private content with no prompt, so what keeps a
web page out is the browser's own headers. A page whose DNS was rebound to this machine sends its own name as ``Host``; a page
on another origin sends its ``Origin``; a browser also says how a request relates to the page it came from. FastMCP guards
``/mcp`` the same way, but its guard never sees ``/api/`` or ``/ui/`` (``OwnerApi`` and ``UiStatic`` answer them first), so this
wraps both, and is FastMCP's own check plus ``Sec-Fetch-Site``.

``Host``: loopback, the address the server is bound to, and the names ``A2KAY_ALLOWED_HOSTS`` lists, else ``421``. ``Origin``: when
sent, the request's own, else ``403``. ``Sec-Fetch-Site``: when sent, ``same-origin`` or ``none`` (an address bar), else ``403``;
a page on another port of the same machine is ``same-site``, which may not read the vault either. A script sends none of these
headers beyond ``Host``, and passes.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastmcp.server.http import HostOriginGuardMiddleware

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, MutableMapping, Sequence

    type Scope = MutableMapping[str, Any]
    type Receive = Callable[[], Awaitable[MutableMapping[str, Any]]]
    type Send = Callable[[MutableMapping[str, Any]], Awaitable[None]]
    type ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

#: What ``Sec-Fetch-Site`` may say: the page's own origin, or no page at all (an address bar, a bookmark).
_OWN = frozenset({"same-origin", "none"})


class OwnerGuard:
    """ASGI wrapper: ``app`` answers a request only when its ``Host``, ``Origin`` and ``Sec-Fetch-Site`` are the owner's."""

    def __init__(self, app: ASGIApp, hosts: Sequence[str] = ()) -> None:
        self._guarded: ASGIApp = HostOriginGuardMiddleware(app, allowed_hosts=list(hosts), mode="strict")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            raw: list[tuple[bytes, bytes]] = list(scope.get("headers", ()))
            fetch = next((v.decode("latin-1") for k, v in raw if k == b"sec-fetch-site"), None)
            if fetch is not None and fetch not in _OWN:
                await _forbidden(send)
                return
        await self._guarded(scope, receive, send)


async def _forbidden(send: Send) -> None:
    body = b"Forbidden Origin"
    headers = [(b"content-type", b"text/plain; charset=utf-8"), (b"content-length", str(len(body)).encode())]
    await send({"type": "http.response.start", "status": 403, "headers": headers})
    await send({"type": "http.response.body", "body": body})


__all__ = ["OwnerGuard"]
