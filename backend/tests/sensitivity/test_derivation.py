"""The effective level on graph nodes and search chunks, and its re-derivation (entity-sensitivity D3, D4)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest

from a2kay.core.schema import EntityType, FieldSpec, IdSpec
from a2kay.core.sensitivity import FULL, NORMAL, PRIVATE, Visibility, rank
from tests._helpers import as_int, decider
from tests.sensitivity._rig import build

if TYPE_CHECKING:
    from pathlib import Path

    from tests.sensitivity._rig import Rig


def _chunk_levels(rig: Rig, ref: str) -> set[int]:
    rows = rig.c.search._rows("SELECT sens FROM search_chunks WHERE node_uri = ?", [f"kay://entity/{ref}"])
    return {as_int(r[0]) for r in rows}


def test_chunks_carry_the_effective_level_and_follow_a_re_mark(tmp_path: Path) -> None:
    rig = build(tmp_path)
    rig.c.search.build(rig.c.layout.vault_root, rig.c.ontology.schemas)
    assert _chunk_levels(rig, rig.refs["restricted_child"]) == {2}
    assert _chunk_levels(rig, rig.refs["private_child"]) == {1}
    assert _chunk_levels(rig, rig.refs["decision"]) == {0}
    e = rig.c.entity_router
    normal = rig.refs["normal"]
    current = asyncio.run(e.read(ref=normal))
    asyncio.run(e.update(ref=normal, version=current.meta.version, fields={"sensitivity": "restricted"}))
    # The decision's file did not change; its chunks moved with its container.
    assert _chunk_levels(rig, rig.refs["decision"]) == {2}


def test_a_new_child_of_a_restricted_container_is_written_restricted(tmp_path: Path) -> None:
    rig = build(tmp_path)
    rig.c.search.build(rig.c.layout.vault_root, rig.c.ontology.schemas)
    made = asyncio.run(
        rig.c.entity_router.create(
            type_="decision", fields=decider(rig.c.entity_router), title="Later", parent=rig.refs["restricted"], body="text\n"
        )
    )
    assert _chunk_levels(rig, made.ref) == {2}


def test_a_kind_default_marks_every_entity_of_it(tmp_path: Path) -> None:
    rig = build(tmp_path)
    schema = rig.c.ontology.get("note")
    rig.c.ontology.upsert(schema.model_copy(update={"sensitivity": "private"}))
    made = asyncio.run(rig.c.entity_router.create(type_="note", title="Diary"))
    node = rig.c.graph.get_node(f"kay://entity/{made.ref}")
    assert node is not None
    assert node.sensitivity == "private"


def test_an_unknown_level_is_refused(tmp_path: Path) -> None:
    rig = build(tmp_path)
    from a2kay.core.typed_errors import ValidationFailedError  # noqa: PLC0415

    with pytest.raises(ValidationFailedError, match="sensitivity"):
        asyncio.run(rig.c.entity_router.create(type_="note", title="X", fields={"sensitivity": "secret"}))


def test_a_field_mark_is_part_of_the_declaration() -> None:
    spec = FieldSpec(name="relationship", type="object", sensitivity="private")
    assert spec.model_dump()["sensitivity"] == "private"
    kind = EntityType(id=IdSpec(type="slug"), name="diary", file_pattern="Diary/{slug}.md", shape="leaf", sensitivity="restricted")
    assert kind.model_dump()["sensitivity"] == "restricted"


def test_levels_rank_and_visibility_admits() -> None:
    assert [rank(None), rank("private"), rank("restricted")] == [0, 1, 2]
    assert NORMAL.admits(None)
    assert not NORMAL.admits("private")
    assert PRIVATE.admits("private")
    assert not PRIVATE.admits("restricted")
    assert FULL.admits("restricted")
    assert Visibility(ceiling=1) == PRIVATE
