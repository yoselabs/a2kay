"""The owner web UI's files: a small static bundle served beside the API (ADR 0078).

``GET /ui/`` is the page, ``GET /ui/<file>`` its script and style. The bundle holds no vault data,
only the code that asks for it, so it is served ahead of the token gate: a browser that has no
token yet must be able to load the page that asks for one. Every read it makes goes to
``/api/<verb>`` (:mod:`a2kay.transport.owner_api`) with the token in the request header, so the
data stays behind the gate.

Only the file kinds in :data:`TYPES` are served, and only from directly under ``root``: a
``..`` or a nested path is a 404, as is any file of another kind that sits in the folder.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, MutableMapping
    from pathlib import Path

    type Scope = MutableMapping[str, Any]
    type Message = MutableMapping[str, Any]
    type Receive = Callable[[], Awaitable[Message]]
    type Send = Callable[[Message], Awaitable[None]]
    type ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

#: Where the UI lives on the server's port.
UI_PREFIX = "/ui/"
#: The file kinds the bundle holds, by suffix.
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
}
#: A page that loads nothing from elsewhere and cannot be framed.
_CSP = "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"


class UiStatic:
    """ASGI wrapper answering ``/`` and ``/ui/...``; every other request goes to ``app``."""

    def __init__(self, app: ASGIApp, root: Path) -> None:
        self._app = app
        self._root = root

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        path: str = scope["path"]
        if path in {"/", "/ui"}:
            await _send(send, 307, b"", [(b"location", UI_PREFIX.encode())])
        elif not path.startswith(UI_PREFIX):
            await self._app(scope, receive, send)
        elif scope["method"] not in {"GET", "HEAD"}:
            await _send(send, 405, b"", [(b"allow", b"GET, HEAD")])
        else:
            await self._file(path.removeprefix(UI_PREFIX) or "index.html", send, head=scope["method"] == "HEAD")

    async def _file(self, name: str, send: Send, *, head: bool) -> None:
        kind = TYPES.get(f".{name.rpartition('.')[2]}") if "." in name else None
        file = self._root / name
        if kind is None or "/" in name or "\\" in name or not file.is_file():
            await _send(send, 404, b"not found", [(b"content-type", b"text/plain")])
            return
        await _send(send, 200, file.read_bytes(), [(b"content-type", kind.encode())], head=head)


async def _send(send: Send, status: int, body: bytes, headers: list[tuple[bytes, bytes]], *, head: bool = False) -> None:
    headers = [
        *headers,
        (b"content-length", str(len(body)).encode()),
        (b"cache-control", b"no-cache"),
        (b"content-security-policy", _CSP.encode()),
        (b"x-content-type-options", b"nosniff"),
    ]
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": b"" if head else body})


__all__ = ["TYPES", "UI_PREFIX", "UiStatic"]
