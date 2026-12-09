"""The owner web UI's files (the top-level ``frontend/`` project's committed Vite build): a static bundle served beside
the API (ADR 0078).

``GET /ui/`` is the page, ``GET /ui/<file>`` its script and style, and any other ``GET /ui/<route>`` is the page again: the app
routes by browser history (ADR 0098), so a reload or a pasted ``/ui/e/<kind>/<id>`` must land on it. ``GET /e/<kind>/<id>`` is an
entity's web link: it redirects to that entity in the page (a2kay-es7d). The bundle holds no vault data,
only the code that asks for it; every read it makes goes to ``/v1/<verb>``
(:mod:`a2kay.transport.owner_api`). Neither takes a token (ADR 0078): both sit behind
:class:`~a2kay.transport.browser_guard.BrowserGuard`, which refuses a page from elsewhere.

Only the file kinds in :data:`TYPES` are served, and only from directly under ``root``: a
``..`` or a nested file path is a 404, as is any file of another kind that sits in the folder.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.uri import EntityURI
from a2kay.core.web_base import forwarded_prefix

if TYPE_CHECKING:
    from starlette.types import ASGIApp, Receive, Scope, Send


def ui_root() -> Path:
    """The folder the bundle is served from. The UI is the top-level ``frontend/`` project (ADR 0078, a2kay-bde0), a React app whose
    Vite build is committed in ``frontend/dist/`` (ADR 0098): an installed wheel carries it as ``a2kay/ui`` (``just build`` copies
    it in); a checkout or the image's editable install serves ``frontend/dist`` at the repo's top, beside ``backend/``."""
    here = Path(__file__).resolve()
    return pick_root(here.parents[1] / "ui", here.parents[4] / "frontend" / "dist")


def pick_root(bundled: Path, source: Path) -> Path:
    """``source`` when it holds the page (a checkout: the committed build, and a copy ``just build`` left in the package is never
    served stale), else ``bundled`` (an installed wheel has no ``frontend/``). A folder alone is not enough: an old checkout
    leaves ``src/a2kay/ui/__pycache__`` behind, and choosing that empty folder made every page a 404."""
    return source if (source / "index.html").is_file() else bundled


#: Where the UI lives on the server's port.
UI_PREFIX = "/ui/"
#: Where an entity's web link lives: ``/e/<kind>/<id>``.
LINK_PREFIX = "/e/"
#: The file kinds the bundle holds, by suffix.
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
}


def is_page_route(path: str) -> bool:
    """Whether ``path`` is a route of the app, to be answered with the page: ``/ui/`` and what is not a file name. A name with a ``.``
    in its last segment is a file request (served or 404, never the page); the one exception is ``/ui/e/...``, whose ids may carry a
    dot (``x.y_z``). A ``..`` segment or a backslash is never a route."""
    if not path.startswith(UI_PREFIX):
        return False
    name = path.removeprefix(UI_PREFIX)
    if "\\" in name or ".." in name.split("/"):
        return False
    return not name or "." not in name.rpartition("/")[2] or name.startswith("e/")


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
        elif path.startswith(LINK_PREFIX):
            await _link(scope, send)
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
            if is_page_route(f"{UI_PREFIX}{name}"):
                await self._file("index.html", send, head=head)
                return
            await _send(send, 404, b"not found", [(b"content-type", b"text/plain")])
            return
        await _send(send, 200, file.read_bytes(), [(b"content-type", kind.encode())], head=head)


async def _link(scope: Scope, send: Send) -> None:
    """Redirect ``/e/<kind>/<id>`` to the entity in the page, under the proxy's prefix; a path no entity has is a 404."""
    if scope["method"] not in {"GET", "HEAD"}:
        await _send(send, 405, b"", [(b"allow", b"GET, HEAD")])
        return
    path: str = scope["path"]
    kind, _, id_ = path.removeprefix(LINK_PREFIX).partition("/")
    try:
        ref = EntityURI(type=kind, id=id_).anchor
    except InvalidArgumentError:
        await _send(send, 404, b"not found", [(b"content-type", b"text/plain")])
        return
    headers = {name.decode("latin-1").lower(): value.decode("latin-1") for name, value in scope.get("headers", ())}
    await _send(send, 307, b"", [(b"location", f"{forwarded_prefix(headers)}{UI_PREFIX}e/{ref}".encode())])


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


__all__ = ["LINK_PREFIX", "TYPES", "UI_PREFIX", "UiStatic", "is_page_route"]
