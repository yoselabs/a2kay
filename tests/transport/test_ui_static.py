"""The UI's static wrapper: what it serves and what it refuses (ADR 0078). The page as the owner
meets it is a scenario in `read_the_vault_over_the_owner_api.feature`."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import pytest

from a2kay.transport.ui_static import UiStatic

if TYPE_CHECKING:
    from collections.abc import MutableMapping
    from pathlib import Path


async def _inner(scope: Any, receive: Any, send: Any) -> None:
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"inner"})


def _get(root: Path, path: str, method: str = "GET") -> tuple[int, dict[bytes, bytes], bytes]:
    sent: list[MutableMapping[str, Any]] = []

    async def receive() -> MutableMapping[str, Any]:
        return {"type": "http.request", "body": b""}

    async def send(message: MutableMapping[str, Any]) -> None:
        sent.append(message)

    asyncio.run(UiStatic(_inner, root)({"type": "http", "path": path, "method": method}, receive, send))
    return sent[0]["status"], dict(sent[0]["headers"]), sent[1]["body"]


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / "index.html").write_text("<p>page</p>", encoding="utf-8")
    (tmp_path / "app.js").write_text("export {};", encoding="utf-8")
    (tmp_path / "__init__.py").write_text("SECRET = 1\n", encoding="utf-8")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "x.js").write_text("1", encoding="utf-8")
    (tmp_path.parent / "outside.js").write_text("1", encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize(
    ("path", "status"),
    [
        ("/ui/", 200),
        ("/ui/app.js", 200),
        ("/ui/__init__.py", 404),
        ("/ui/sub/x.js", 404),
        ("/ui/../outside.js", 404),
        ("/ui/..%2Foutside.js", 404),
        ("/ui/%2e%2e/outside.js", 404),
        ("/ui/missing.css", 404),
        ("/ui/sub", 404),
        ("/ui", 307),
        ("/", 307),
        ("/api/entity_read", 200),
        ("/mcp/", 200),
    ],
)
def test_it_serves_the_bundle_and_nothing_else(root: Path, path: str, status: int) -> None:
    got, _headers, body = _get(root, path)
    assert got == status
    if status == 200 and not path.startswith("/ui"):
        assert body == b"inner"  # not the UI's: the wrapped app answers


def test_a_file_carries_its_type_and_the_page_policy(root: Path) -> None:
    _status, headers, body = _get(root, "/ui/app.js")
    assert headers[b"content-type"].startswith(b"text/javascript")
    assert b"default-src 'self'" in headers[b"content-security-policy"]
    assert headers[b"x-content-type-options"] == b"nosniff"
    assert body == b"export {};"


def test_only_a_read_is_answered(root: Path) -> None:
    assert _get(root, "/ui/", "POST")[0] == 405
    status, _headers, body = _get(root, "/ui/", "HEAD")
    assert (status, body) == (200, b"")
