from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.uri import EntityURI
from a2kay.core.web_base import forwarded_prefix

if TYPE_CHECKING:
    from starlette.types import ASGIApp, Receive, Scope, Send


def ui_root() -> Path:
    here = Path(__file__).resolve()
    return pick_root(here.parents[1] / "ui", here.parents[4] / "frontend" / "dist")


def pick_root(bundled: Path, source: Path) -> Path:
    return source if (source / "index.html").is_file() else bundled


UI_PREFIX = "/ui/"
LINK_PREFIX = "/e/"
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
}


def is_page_route(path: str) -> bool:
    if not path.startswith(UI_PREFIX):
        return False
    name = path.removeprefix(UI_PREFIX)
    if "\\" in name or ".." in name.split("/"):
        return False
    return not name or "." not in name.rpartition("/")[2] or name.startswith("e/")


_CSP = "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"


class UiStatic:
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
