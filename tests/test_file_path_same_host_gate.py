"""`file_path` is schema-gated on same-host (attachment-ingestion §2, mcp-surface).

Bytes no longer cross the wire at all: the public inline `file: bytes` param is
gone (§1), and the replacement `file_path` asks the server to read its **own**
filesystem. That is only meaningful when the caller shares that filesystem, so
off-host the param is withheld by **schema absence** — not present-and-rejected.
A param the model cannot see is a param it cannot be talked into misusing.

ADR 0034 clause 1 said "stdio only". The owner-bridge shipped after it and made
loopback HTTP the primary local mode, so the gate is same-host: stdio OR a bind
only this machine can reach.

These read the advertised tool schemas through an in-memory `fastmcp.Client`, which
is what a real session introspects.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from fastmcp import Client

from a2kay.app import build_components
from a2kay.serve import build_serve_server, is_same_host

if TYPE_CHECKING:
    from pathlib import Path

_FROZEN_MCP_TOOLS = {
    "entity_create",
    "entity_update",
    "entity_delete",
    "entity_move",
    "entity_read",
    "search",
    "graph_query",
    "graph_validate_vault",
    "sync",
    "meta_intro",
    "meta_feedback",
    "entity_download",
    "entity_fetch_resource",
}


def _schemas(tmp_path: Path, *, transport: str, host: str) -> tuple[dict[str, Any], set[str]]:
    c = build_components("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    server = build_serve_server(c, transport=transport, host=host)

    async def _drive() -> tuple[dict[str, Any], set[str]]:
        async with Client(server) as client:
            tools = await client.list_tools()
            return {t.name: t.inputSchema for t in tools}, {t.name for t in tools}

    return asyncio.run(_drive())


def _params(schema: Any) -> set[str]:
    return set((schema or {}).get("properties", {}))


# --- the predicate ----------------------------------------------------------


def test_same_host_predicate() -> None:
    assert is_same_host("stdio", "0.0.0.0") is True, "stdio has no network peer at all"
    assert is_same_host("http", "127.0.0.1") is True
    assert is_same_host("http", "::1") is True
    assert is_same_host("http", "LOCALHOST") is True, "host comparison is case-insensitive"
    assert is_same_host("http", "0.0.0.0") is False, "a wildcard bind is reachable off-box"
    assert is_same_host("http", "192.168.1.10") is False
    assert is_same_host("http", "a2kay.example.com") is False


# --- schema presence --------------------------------------------------------


def test_stdio_exposes_file_path(tmp_path: Path) -> None:
    schemas, _ = _schemas(tmp_path, transport="stdio", host="127.0.0.1")
    assert "file_path" in _params(schemas["entity_create"])
    assert "file_path" in _params(schemas["entity_update"])


def test_loopback_http_exposes_file_path(tmp_path: Path) -> None:
    """The owner daemon's own configuration — the one that must keep working."""
    schemas, _ = _schemas(tmp_path, transport="http", host="127.0.0.1")
    assert "file_path" in _params(schemas["entity_create"])
    assert "file_path" in _params(schemas["entity_update"])


def test_routable_bind_hides_file_path(tmp_path: Path) -> None:
    schemas, _ = _schemas(tmp_path, transport="http", host="0.0.0.0")
    assert "file_path" not in _params(schemas["entity_create"])
    assert "file_path" not in _params(schemas["entity_update"])
    # Only that one param is withheld — the verbs are otherwise whole.
    for verb in ("entity_create", "entity_update"):
        assert "attachment_name" in _params(schemas[verb])
        assert "type" in _params(schemas[verb])


def test_gating_changes_params_never_the_tool_set(tmp_path: Path) -> None:
    """The frozen thirteen is a tool-set invariant; this change touches parameters only."""
    _, stdio_tools = _schemas(tmp_path / "a", transport="stdio", host="127.0.0.1")
    _, loopback_tools = _schemas(tmp_path / "b", transport="http", host="127.0.0.1")
    _, remote_tools = _schemas(tmp_path / "c", transport="http", host="0.0.0.0")
    assert stdio_tools == loopback_tools == remote_tools == _FROZEN_MCP_TOOLS


# --- no inline bytes anywhere ----------------------------------------------


def test_no_mcp_tool_advertises_an_inline_bytes_param(tmp_path: Path) -> None:
    """The removed footgun stays removed, on every binding (attachment-ingestion §1).

    An LLM caller cannot produce raw bytes; handed a `bytes` param it passes a path
    string, which was silently UTF-8-encoded and stored as the file's content. The
    guard is schema-shaped so a re-introduction anywhere fails here.
    """
    for transport, host in (("stdio", "127.0.0.1"), ("http", "127.0.0.1"), ("http", "0.0.0.0")):
        schemas, _ = _schemas(tmp_path / f"{transport}-{host}", transport=transport, host=host)
        for name, schema in schemas.items():
            props = (schema or {}).get("properties", {})
            assert "file" not in props, f"{name} re-introduced an inline bytes param"
            for pname, pschema in props.items():
                fmt = str(pschema.get("format", ""))
                assert fmt not in {"binary", "byte"}, f"{name}.{pname} advertises raw bytes ({fmt})"
