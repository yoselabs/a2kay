"""Referential + pattern-shape validation (ADR 0027 D-5/D-6, change 1 groups 5-6)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest

from a2kay.core.schema import EntityType, RelationSpec
from a2kay.core.typed_errors import ValidationError
from a2kay.routers.entity import EntityRouter
from a2kay.routers.graph import GraphRouter
from a2kay.routers.ontology import OntologyRouter
from a2kay.services.graph_store import GraphStore
from a2kay.services.validation import ValidationService, check_pattern_shape, check_shape_mismatch, schema_findings
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path


def _setup(tmp_path: Path):
    v = build_vault(tmp_path)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    validation = ValidationService(schemas=ontology.schemas, ref_resolver=graph)
    entity = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    ontology_router = OntologyRouter(store=ontology, validation=validation)
    graph_router = GraphRouter(graph=graph, validation=validation, vault=layout.vault_root)
    return entity, ontology_router, graph_router, layout


# --- group 6: pattern↔cardinality consistency --------------------------------


def test_bootstrap_schemas_have_no_pattern_findings(tmp_path: Path) -> None:
    _, _, graph_router, _ = _setup(tmp_path)
    report = asyncio.run(graph_router.validate_vault())
    pattern = [f for f in report.schema_findings if f.check == "pattern_cardinality_mismatch"]
    assert pattern == []


def test_card_n_pattern_without_grouping_folder_flagged() -> None:
    # A parent that mixes MULTIPLE card-n kinds needs each grouped into its own
    # folder so the kinds don't collide in the parent's directory.
    parent = EntityType(
        name="album",
        file_pattern="Albums/{id}/README.md",
        allowed_relations=(
            RelationSpec(name="photo", type_="photo", cardinality="0..n"),
            RelationSpec(name="clip", type_="clip", cardinality="0..n"),
        ),
    )
    # card-n child but a FLAT pattern (no grouping folder under {parent_path}).
    photo_flat = EntityType(name="photo", file_pattern="{parent_path}/{slug}.md")
    assert check_pattern_shape(photo_flat, [parent, photo_flat]) == ["pattern_cardinality_mismatch:missing_grouping_folder"]
    # add a grouping folder → clean
    photo_grouped = EntityType(name="photo", file_pattern="{parent_path}/photos/{slug}.md")
    assert check_pattern_shape(photo_grouped, [parent, photo_grouped]) == []


def test_sole_cardn_child_of_a_dedicated_container_may_sit_flat() -> None:
    # A container whose ONLY card-n child is one kind is itself the grouping folder
    # (register → register_item): the child may sit flat, no `items/` needed.
    register = EntityType(
        name="register",
        file_pattern="{parent_path}/registers/{slug}/README.md",
        allowed_relations=(RelationSpec(name="register_item", type_="register_item", cardinality="0..n"),),
    )
    item_flat = EntityType(name="register_item", file_pattern="{parent_path}/{n:04}-{slug}.md")
    assert check_pattern_shape(item_flat, [register, item_flat]) == []


def test_card_1_flat_pattern_passes() -> None:
    parent = EntityType(
        name="p",
        file_pattern="P/{id}/README.md",
        required_relations=(RelationSpec(name="tl", type_="tl", cardinality="1"),),
    )
    tl = EntityType(name="tl", file_pattern="{parent_path}/tl.md")
    assert check_pattern_shape(tl, [parent, tl]) == []


def test_update_child_to_flat_pattern_blocks_when_card_n(tmp_path: Path) -> None:
    _, ontology_router, _, _ = _setup(tmp_path)
    # register photo (grouped, valid) then album referencing it card-n
    asyncio.run(
        ontology_router.register(definition={"name": "photo", "file_pattern": "{parent_path}/photos/{slug}.md", "when_to_use": "x"})
    )
    asyncio.run(ontology_router.register(definition={"name": "clip", "file_pattern": "{parent_path}/clips/{slug}.md", "when_to_use": "x"}))
    # album mixes TWO card-n kinds, so each needs its own grouping folder.
    asyncio.run(
        ontology_router.register(
            definition={
                "name": "album",
                "file_pattern": "Albums/{id}/README.md",
                "when_to_use": "x",
                "allowed_relations": [
                    {"name": "photo", "type": "photo", "cardinality": "0..n"},
                    {"name": "clip", "type": "clip", "cardinality": "0..n"},
                ],
            }
        )
    )
    # photo is now card-n; updating it to a FLAT pattern must block (D-5)
    with pytest.raises(ValidationError) as exc:
        asyncio.run(ontology_router.update(type_="photo", patch={"file_pattern": "{parent_path}/{slug}.md"}))
    assert exc.value.details["reason"] == "pattern_cardinality_mismatch"


def test_register_parent_before_child_is_allowed_and_warns(tmp_path: Path) -> None:
    _, ontology_router, graph_router, _ = _setup(tmp_path)
    # Registering a parent whose composition names a not-yet-registered child is
    # allowed (incremental authoring); the dangling reference surfaces as a warn.
    asyncio.run(
        ontology_router.register(
            definition={
                "name": "box",
                "file_pattern": "Boxes/{id}/README.md",
                "when_to_use": "x",
                "allowed_relations": [{"name": "ghost", "type": "ghost", "cardinality": "0..n"}],
            }
        )
    )
    report = asyncio.run(graph_router.validate_vault())
    unknown = [f for f in report.schema_findings if f.check == "composition_unknown_type"]
    assert any(f.type == "box" and "ghost" in f.reason and f.severity == "warn" for f in unknown)


# --- shape↔pattern consistency (shape-and-convert, D-2) ----------------------


def test_declared_shape_agreeing_with_pattern_is_clean() -> None:
    container = EntityType(name="area", file_pattern="Areas/{id}-{slug}/README.md", shape="container")
    leaf = EntityType(name="note", file_pattern="Notes/{slug}.md", shape="leaf")
    assert check_shape_mismatch(container) == []
    assert check_shape_mismatch(leaf) == []


def test_absent_shape_never_mismatches() -> None:
    assert check_shape_mismatch(EntityType(name="note", file_pattern="Notes/{slug}.md")) == []


def test_declared_shape_disagreeing_with_pattern_flagged() -> None:
    # shape: leaf on a container pattern (…/README.md).
    bad = EntityType(name="area", file_pattern="Areas/{id}-{slug}/README.md", shape="leaf")
    assert check_shape_mismatch(bad) == ["schema_shape_mismatch:declared=leaf inferred=container"]


def test_shape_mismatch_surfaces_in_validate_vault(tmp_path: Path) -> None:
    schemas = {"area": EntityType(name="area", file_pattern="Areas/{id}-{slug}/README.md", shape="leaf")}
    graph = GraphStore.open(tmp_path / "g.duckdb")
    validation = ValidationService(schemas=schemas, ref_resolver=graph)
    graph_router = GraphRouter(graph=graph, validation=validation, vault=tmp_path)
    report = asyncio.run(graph_router.validate_vault())
    mismatch = [f for f in report.schema_findings if f.check == "schema_shape_mismatch"]
    assert any(f.type == "area" and f.severity == "warn" for f in mismatch)


def test_bootstrap_schemas_have_no_shape_mismatch(tmp_path: Path) -> None:
    _, _, graph_router, _ = _setup(tmp_path)
    report = asyncio.run(graph_router.validate_vault())
    assert [f for f in report.schema_findings if f.check == "schema_shape_mismatch"] == []


# --- group 5: referential validation -----------------------------------------


def test_composition_unknown_type_warns_in_validate_vault_for_loaded_drift(tmp_path: Path) -> None:
    # Loaded (bootstrapped-style) drift is baselined to a warning, not a block.
    schemas = {
        "box": EntityType(
            name="box",
            file_pattern="Boxes/{id}/README.md",
            allowed_relations=(RelationSpec(name="ghost", type_="ghost", cardinality="0..n"),),
        ),
    }
    graph = GraphStore.open(tmp_path / "g.duckdb")
    validation = ValidationService(schemas=schemas, ref_resolver=graph)
    graph_router = GraphRouter(graph=graph, validation=validation, vault=tmp_path)
    report = asyncio.run(graph_router.validate_vault())
    unknown = [f for f in report.schema_findings if f.check == "composition_unknown_type"]
    assert any(f.type == "box" and "ghost" in f.reason and f.severity == "warn" for f in unknown)


def test_schema_findings_pure_unknown_type() -> None:
    schemas = {
        "box": EntityType(
            name="box",
            file_pattern="Boxes/{id}/README.md",
            allowed_relations=(RelationSpec(name="ghost", type_="ghost", cardinality="0..n"),),
        ),
    }
    findings = schema_findings(schemas)
    assert any(f.type_ == "box" and f.check == "composition_unknown_type" for f in findings)


def test_child_type_not_permitted_rejected(tmp_path: Path) -> None:
    entity, ontology_router, _, _layout = _setup(tmp_path)
    # a container type with an EMPTY composition
    asyncio.run(ontology_router.register(definition={"name": "box", "file_pattern": "Boxes/{id}/README.md", "when_to_use": "x"}))
    asyncio.run(entity.create(type_="box", id_="b1", frontmatter={"title": "B"}))
    with pytest.raises(ValidationError) as exc:
        asyncio.run(entity.create(type_="decision", parent="b1", slug="x", frontmatter={"title": "X"}, args={"n": 1}))
    assert exc.value.details["reason"] == "child_type_not_permitted"


def test_the_refusal_names_where_the_child_can_go(tmp_path: Path) -> None:
    """Self-correcting, like `UnknownTypeError`'s `registered` set (a2kay-ryi).

    A refusal that only says no makes an agent guess. `decision` is composed by
    `project`, `research` and `stage`, and neither the child nor the rejected parent
    declares that — it is read off every other type's composition (ADR 0027 D-2).
    """
    entity, ontology_router, _, _layout = _setup(tmp_path)
    asyncio.run(ontology_router.register(definition={"name": "box", "file_pattern": "Boxes/{id}/README.md", "when_to_use": "x"}))
    asyncio.run(entity.create(type_="box", id_="b1", frontmatter={"title": "B"}))
    with pytest.raises(ValidationError) as exc:
        asyncio.run(entity.create(type_="decision", parent="b1", slug="x", frontmatter={"title": "X"}, args={"n": 1}))
    assert exc.value.details["valid_parents"] == ["project", "research", "stage"]
    assert "project, research, stage" in str(exc.value)


def test_a_child_no_type_composes_says_so(tmp_path: Path) -> None:
    """An empty `valid_parents` is a different answer from a wrong parent, and says so."""
    entity, ontology_router, _, _layout = _setup(tmp_path)
    asyncio.run(ontology_router.register(definition={"name": "box", "file_pattern": "Boxes/{id}/README.md", "when_to_use": "x"}))
    asyncio.run(
        ontology_router.register(definition={"name": "orphan", "file_pattern": "{parent_path}/orphans/{slug}.md", "when_to_use": "x"})
    )
    asyncio.run(entity.create(type_="box", id_="b1", frontmatter={"title": "B"}))
    with pytest.raises(ValidationError) as exc:
        asyncio.run(entity.create(type_="orphan", parent="b1", slug="x", frontmatter={"title": "X"}))
    assert exc.value.details["valid_parents"] == []
    assert "no registered type composes orphan" in str(exc.value)


def test_second_card1_child_rejected(tmp_path: Path) -> None:
    entity, _, _, _layout = _setup(tmp_path)
    # project auto-emits its required card-1 timeline
    asyncio.run(entity.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    # a second timeline under the same project must be rejected on cardinality
    with pytest.raises(ValidationError) as exc:
        asyncio.run(entity.create(type_="timeline", parent="136", slug="extra", frontmatter={"title": "Extra"}))
    assert exc.value.details["reason"] == "cardinality_per_parent_exceeded"
