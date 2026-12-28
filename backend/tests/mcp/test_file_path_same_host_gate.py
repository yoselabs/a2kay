from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest
from fastmcp import Client

from a2kay.serve import build_serve_server, is_same_host
from tests._helpers import as_map, as_str, maps, structured
from tests._vault import init_and_build

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from tests._helpers import Wire

_FROZEN_MCP_TOOLS = {"intro", "find", "read", "create", "update", "delete", "attachment", "feedback"}


def _schemas(tmp_path: Path, *, transport: str, host: str) -> tuple[dict[str, dict[str, object]], set[str]]:
    c = init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    server = build_serve_server(c, transport=transport, host=host)

    async def _drive() -> tuple[dict[str, dict[str, object]], set[str]]:
        async with Client(server) as client:
            tools = await client.list_tools()
            return {t.name: t.inputSchema for t in tools}, {t.name for t in tools}

    return asyncio.run(_drive())


def _params(schema: Mapping[str, object] | None) -> set[str]:
    return set(as_map((schema or {}).get("properties", {})))


def test_same_host_predicate() -> None:
    assert is_same_host("stdio", "0.0.0.0") is True, "stdio has no network peer at all"
    assert is_same_host("http", "127.0.0.1") is True
    assert is_same_host("http", "::1") is True
    assert is_same_host("http", "LOCALHOST") is True, "host comparison is case-insensitive"
    assert is_same_host("http", "0.0.0.0") is False, "a wildcard bind is reachable off-box"
    assert is_same_host("http", "192.168.1.10") is False
    assert is_same_host("http", "a2kay.example.com") is False


@pytest.mark.parametrize(
    ("transport", "host"),
    [
        pytest.param("stdio", "127.0.0.1", id="stdio_exposes_attach"),
        pytest.param("http", "127.0.0.1", id="loopback_http_exposes_attach"),
    ],
)
def test_a_same_host_binding_exposes_attach(tmp_path: Path, transport: str, host: str) -> None:
    schemas, _ = _schemas(tmp_path, transport=transport, host=host)
    assert {"attach", "body_file"} <= _params(schemas["create"])
    assert {"attach", "body_file"} <= _params(schemas["update"])


def test_routable_bind_hides_attach(tmp_path: Path) -> None:
    schemas, _ = _schemas(tmp_path, transport="http", host="0.0.0.0")
    assert not {"attach", "body_file"} & _params(schemas["create"])
    assert not {"attach", "body_file"} & _params(schemas["update"])
    assert {"type", "title", "fields"} <= _params(schemas["create"])
    assert {"ref", "version", "fields"} <= _params(schemas["update"])
    assert "local_file" not in str(schemas["create"])


def test_gating_changes_params_never_the_tool_set(tmp_path: Path) -> None:
    _, stdio_tools = _schemas(tmp_path / "a", transport="stdio", host="127.0.0.1")
    _, loopback_tools = _schemas(tmp_path / "b", transport="http", host="127.0.0.1")
    _, remote_tools = _schemas(tmp_path / "c", transport="http", host="0.0.0.0")
    assert stdio_tools == loopback_tools == remote_tools == _FROZEN_MCP_TOOLS


def test_no_mcp_tool_advertises_an_inline_bytes_param(tmp_path: Path) -> None:
    for transport, host in (("stdio", "127.0.0.1"), ("http", "127.0.0.1"), ("http", "0.0.0.0")):
        schemas, _ = _schemas(tmp_path / f"{transport}-{host}", transport=transport, host=host)
        for name, schema in schemas.items():
            props = as_map((schema or {}).get("properties", {}))
            assert "file" not in props, f"{name} re-introduced an inline bytes param"
            for pname, pschema in props.items():
                fmt = str(as_map(pschema).get("format", ""))
                assert fmt not in {"binary", "byte"}, f"{name}.{pname} advertises raw bytes ({fmt})"


@pytest.mark.parametrize(("transport", "host"), [("stdio", "127.0.0.1"), ("http", "0.0.0.0")], ids=["same_host", "routable"])
def test_a_batch_read_takes_no_local_file_whatever_the_binding(tmp_path: Path, transport: str, host: str) -> None:
    c = init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    server = build_serve_server(c, transport=transport, host=host)

    async def _drive() -> tuple[set[str], dict[str, Wire]]:
        async with Client(server) as client:
            schema = next(t.inputSchema for t in await client.list_tools() if t.name == "read")
            result = await client.call_tool("read", {"refs": [{"ref": "project/7", "attach": "survey.txt"}]}, raise_on_error=False)
            return set(schema["properties"]), structured(result)

    params, reply = asyncio.run(_drive())
    assert not {"attach", "body_file"} & params
    (refused,) = maps(reply["results"])
    assert refused["code"] == "invalid_argument"
    assert "refs[0].attach is not an argument an item takes" in as_str(refused["message"])
