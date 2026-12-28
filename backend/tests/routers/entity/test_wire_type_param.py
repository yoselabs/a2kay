from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest
from fastmcp import Client

from a2kay.mcp.server import fastmcp_server_from_components
from tests._helpers import as_list, as_map, as_str, structured
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path


def _schemas(tmp_path: Path) -> dict[str, dict[str, object]]:
    c = init_and_build("wire-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    server = fastmcp_server_from_components(c)

    async def _run() -> dict[str, dict[str, object]]:
        async with Client(server) as client:
            return {t.name: t.inputSchema for t in await client.list_tools()}

    return asyncio.run(_run())


def test_an_existing_entity_is_addressed_by_one_ref(tmp_path: Path) -> None:
    schemas = _schemas(tmp_path)
    for tool in ("read", "update", "delete", "attachment"):
        props = set(as_map(schemas[tool]["properties"]))
        assert "ref" in props, f"{tool} takes `ref`; got {sorted(props)}"
        assert ("ref" in as_list(schemas[tool].get("required", []))) == (tool == "attachment"), tool
        assert not props & {"type", "id", "type_", "id_", "uri", "path"}, f"{tool} must not take {sorted(props)}"


@pytest.mark.parametrize(
    ("tool", "takes", "refused"),
    [
        pytest.param(
            "create",
            {"type", "title", "id", "parent", "fields", "body"},
            {"type_", "id_", "kind", "slug", "args", "frontmatter", "path", "file_path"},
            id="create-names-its-entity-by-type-and-title",
        ),
        pytest.param(
            "update",
            {"ref", "parent", "fields", "add", "remove", "version"},
            {"id", "new_id", "new_path", "path"},
            id="update-cannot-change-an-id",
        ),
    ],
)
def test_a_write_takes_its_arguments_and_no_storage_names(tmp_path: Path, tool: str, takes: set[str], refused: set[str]) -> None:
    props = set(as_map(_schemas(tmp_path)[tool]["properties"]))
    assert takes <= props
    assert not props & refused


def test_a_type_keyed_create_binds_and_reads_back(tmp_path: Path) -> None:
    c = init_and_build("wire-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    server = fastmcp_server_from_components(c)

    async def _run() -> object:
        async with Client(server) as client:
            created = await client.call_tool("create", {"type": "project", "body": "Notes.\n", "title": "Acme Rollout"})
            return await client.call_tool("read", {"ref": structured(created)["ref"]})

    read = structured(asyncio.run(_run()))
    assert read["title"] == "Acme Rollout"
    assert as_str(read["ref"]).startswith("project/")
    assert not {"type", "id"} & set(read)
