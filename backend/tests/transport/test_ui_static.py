"""The UI's static wrapper: what it serves and what it refuses (ADR 0078). The page as the owner
meets it is a scenario in `read_the_vault_over_the_owner_api.feature`."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest

from a2kay.transport.ui_static import UiStatic, pick_root, ui_root

if TYPE_CHECKING:
    from pathlib import Path

    from starlette.types import Message, Receive, Scope, Send


async def _inner(scope: Scope, receive: Receive, send: Send) -> None:
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"inner"})


def _get(root: Path, path: str, method: str = "GET", headers: dict[str, str] | None = None) -> tuple[int, dict[bytes, bytes], bytes]:
    sent: list[Message] = []

    async def receive() -> Message:
        return {"type": "http.request", "body": b""}

    async def send(message: Message) -> None:
        sent.append(message)

    raw = [(k.encode(), v.encode()) for k, v in (headers or {}).items()]
    asyncio.run(UiStatic(_inner, root)({"type": "http", "path": path, "method": method, "headers": raw}, receive, send))
    return sent[0]["status"], dict(sent[0]["headers"]), sent[1]["body"]


def test_the_served_folder_is_the_ui_project_and_holds_the_page() -> None:
    assert (ui_root() / "index.html").is_file()
    assert (ui_root() / "app.js").is_file()


def test_a_bundled_folder_without_the_page_does_not_shadow_the_source_tree(tmp_path: Path) -> None:
    # An old checkout leaves `src/a2kay/ui/__pycache__` behind; the page must still come from `frontend/`.
    bundled, source = tmp_path / "bundled", tmp_path / "source"
    (bundled / "__pycache__").mkdir(parents=True)
    source.mkdir()
    (source / "index.html").write_text("<p>page</p>", encoding="utf-8")
    assert pick_root(bundled, source) == source
    (bundled / "index.html").write_text("<p>page</p>", encoding="utf-8")
    assert pick_root(bundled, source) == source, "a checkout serves its live files, never the copy a build left"


def test_an_installed_wheel_without_a_source_tree_serves_the_bundled_folder(tmp_path: Path) -> None:
    bundled = tmp_path / "bundled"
    bundled.mkdir()
    (bundled / "index.html").write_text("<p>page</p>", encoding="utf-8")
    assert pick_root(bundled, tmp_path / "no-frontend-here") == bundled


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
        ("/ui", 307),
        ("/", 307),
        ("/v1/entity_read", 200),
        ("/mcp/", 200),
    ],
)
def test_it_serves_the_bundle_and_nothing_else(root: Path, path: str, status: int) -> None:
    got, _headers, body = _get(root, path)
    assert got == status
    if status == 200 and not path.startswith("/ui"):
        assert body == b"inner"  # not the UI's: the wrapped app answers


@pytest.mark.parametrize("path", ["/ui/palette", "/ui/sub", "/ui/e/doc/q3-notes", "/ui/e/doc/x.y_z-1", "/ui/e/doc/a/b", "/ui/e/doc/q3.js"])
def test_a_route_that_is_no_built_file_gets_the_page_so_a_reload_keeps_the_url(root: Path, path: str) -> None:
    """History routing (ADR 0098): `/ui/<route>` is the app's, not a file; the fallback is the page, never another file."""
    status, headers, body = _get(root, path)
    assert (status, body) == (200, b"<p>page</p>")
    assert headers[b"content-type"].startswith(b"text/html")


@pytest.mark.parametrize("path", ["/ui/palette.js", "/ui/a/b.js", "/ui/e/../outside.js", "/ui/..%5Coutside.js", "/ui/x.py", "/ui/sub/.."])
def test_the_fallback_never_serves_a_file_name_that_is_nested_or_not_a_served_kind(root: Path, path: str) -> None:
    status, _headers, body = _get(root, path)
    assert status == 404
    assert body == b"not found"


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


@pytest.mark.parametrize(
    ("path", "headers", "location"),
    [
        ("/e/doc/q3-notes", {}, "/ui/e/doc/q3-notes"),
        ("/e/project/085", {}, "/ui/e/project/85"),  # the canonical id, ADR 0032
        ("/e/doc/x.y_z-1", {}, "/ui/e/doc/x.y_z-1"),
        ("/e/doc/q3-notes", {"x-forwarded-prefix": "/kay"}, "/kay/ui/e/doc/q3-notes"),
        ("/e/doc/q3-notes", {"x-forwarded-prefix": "//evil.example"}, "/ui/e/doc/q3-notes"),  # a header is not part of the address
    ],
)
def test_a_web_link_redirects_to_the_entity_in_the_ui(root: Path, path: str, headers: dict[str, str], location: str) -> None:
    status, got, _body = _get(root, path, headers=headers)
    assert status == 307
    assert got[b"location"] == location.encode()


@pytest.mark.parametrize(
    "path", ["/e/", "/e/doc", "/e/doc/", "/e/Doc/x", "/e/doc/a%20b", "/e/doc/a/b", "/e/doc/a%23b", "/e/doc/%C3%9C", "/e/doc/?x"]
)
def test_a_web_link_to_no_entity_shape_is_not_found_and_never_redirected(root: Path, path: str) -> None:
    status, got, _body = _get(root, path)
    assert status == 404
    assert b"location" not in got


def test_a_web_link_takes_only_get_and_head(root: Path) -> None:
    assert _get(root, "/e/doc/x", "POST")[0] == 405
    assert _get(root, "/e/doc/x", "HEAD")[0] == 307
