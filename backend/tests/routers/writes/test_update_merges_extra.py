"""An update merges `extra` by key (extra-merges-on-update).

A plain read leaves `extra` out, so an agent that reads, adds one key and writes `extra`
back never saw the other keys. Under replace semantics that write deleted them.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest
from fastmcp import Client

from a2kay.core.schema import FieldSpec
from a2kay.core.writes.field_patch import apply_patch
from a2kay.mcp.server import fastmcp_server_from_components
from a2kay.routers.entity import EntityRouter
from tests._helpers import dig, run, structured
from tests._vault import init_and_build
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

_EXTRA = {"source": "Acme wiki", "rows": {"a": 1, "b": 2}}


def _entity(tmp_path: Path) -> EntityRouter:
    v = build_vault(tmp_path)
    entity = v.entity_router()
    run(entity.create(type_="project", id_="1", title="Acme", fields={"status": "open", "extra": _EXTRA}, body="Notes.\n"))
    return entity


def _extra(entity: EntityRouter) -> object:
    return run(entity.read(ref="project/1", section="*")).fields.get("extra")


def test_a_key_added_after_a_plain_read_keeps_the_others(tmp_path: Path) -> None:
    entity = _entity(tmp_path)
    plain = run(entity.read(ref="project/1"))
    assert "extra" not in plain.fields

    run(entity.update(ref="project/1", version=plain.meta.version, fields={"extra": {"reviewed": True}}))

    assert _extra(entity) == {**_EXTRA, "reviewed": True}


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        pytest.param({"extra": {"source": None, "rows": {"a": None}}}, {"rows": {"b": 2}}, id="a_null_removes_that_key_only"),
        pytest.param({"status": "closed"}, _EXTRA, id="an_update_without_extra_leaves_it_untouched"),
    ],
)
def test_an_update_merges_extra_by_key(tmp_path: Path, fields: dict[str, object], expected: dict[str, object]) -> None:
    entity = _entity(tmp_path)
    version = run(entity.read(ref="project/1")).meta.version

    run(entity.update(ref="project/1", version=version, fields=fields))

    assert _extra(entity) == expected


def test_sending_extra_as_it_is_stored_changes_nothing(tmp_path: Path) -> None:
    entity = _entity(tmp_path)
    version = run(entity.read(ref="project/1")).meta.version

    result = run(entity.update(ref="project/1", version=version, fields={"extra": {"source": "Acme wiki"}}))

    assert result.changed is False


def test_the_update_description_teaches_the_merge() -> None:
    doc = EntityRouter.update.__doc__ or ""
    assert "extra" in doc
    assert "null" in doc


def test_a_null_in_extra_survives_the_mcp_wire(tmp_path: Path) -> None:
    """A null inside `fields.extra` must reach the store; pruning it on the way in would lose the delete."""
    server = fastmcp_server_from_components(init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config"))

    async def _go() -> object:
        async with Client(server) as client:
            await client.call_tool(
                "create", {"type": "project", "body": "Notes.\n", "id": "1", "title": "Acme", "fields": {"extra": _EXTRA}}
            )
            read = structured(await client.call_tool("read", {"ref": "project/1"}))
            version = dig(read, "meta", "version")
            await client.call_tool("update", {"ref": "project/1", "version": version, "fields": {"extra": {"source": None}}})
            star = structured(await client.call_tool("read", {"ref": "project/1", "section": "*"}))
            return dig(star, "fields", "extra")

    assert asyncio.run(_go()) == {"rows": {"a": 1, "b": 2}}


def test_a_non_mapping_extra_is_replaced_whole() -> None:
    """A kind may override `extra` as a string; that value is replaced, never merged."""
    plain = [FieldSpec(name="extra", type="string")]
    target: dict[str, object] = {"extra": {"a": 1}}
    apply_patch(target, plain, (), fields={"extra": "plain"})
    assert target == {"extra": "plain"}
    merged: dict[str, object] = {"extra": "plain"}
    apply_patch(merged, [FieldSpec(name="extra", type="object")], (), fields={"extra": {"a": 1, "b": None}})
    assert merged == {"extra": {"a": 1}}
