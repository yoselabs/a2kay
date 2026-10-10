"""Referential + pattern-shape validation (ADR 0027 D-5/D-6, change 1 groups 5-6)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest

from a2kay.core.schema import EntityType
from a2kay.core.typed_errors import A2KayError, ChildTypeNotPermittedError
from a2kay.routers.entity import EntityRouter
from a2kay.routers.graph import GraphRouter
from a2kay.routers.ontology import OntologyRouter
from a2kay.services.graph_store import GraphStore
from a2kay.services.validation import ValidationService, check_pattern_shape, check_shape_mismatch, schema_findings
from tests._vault import add_timeline_companion
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path


def _setup(tmp_path: Path, *, companion: bool = False):
    v = build_vault(tmp_path)
    if companion:
        add_timeline_companion(v.ontology)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    validation = ValidationService(schemas=ontology, ref_resolver=graph)
    entity = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    ontology_router = OntologyRouter(store=ontology, validation=validation)
    graph_router = GraphRouter(graph=graph, validation=validation, vault=layout.vault_root)
    return entity, ontology_router, graph_router, layout


# --- group 6: pattern↔cardinality consistency --------------------------------


@pytest.mark.parametrize(
    "check",
    [
        pytest.param("pattern_cardinality_mismatch", id="no-pattern-findings"),
        # shape↔pattern consistency (shape-and-convert, D-2)
        pytest.param("schema_shape_mismatch", id="no-shape-mismatch"),
    ],
)
def test_bootstrap_schemas_have_no_findings_of(tmp_path: Path, check: str) -> None:
    _, _, graph_router, _ = _setup(tmp_path)
    report = asyncio.run(graph_router.validate_vault())
    assert [f for f in report.schema_findings if f.check == check] == []


def test_card_n_pattern_without_grouping_folder_flagged() -> None:
    # A parent that mixes MULTIPLE card-n kinds needs each grouped into its own
    # folder so the kinds don't collide in the parent's directory.
    parent = EntityType(
        name="album",
        file_pattern="Albums/{id}/README.md",
        shape="container",
        children={"photo": "0..n", "clip": "0..n"},
    )
    # card-n child but a FLAT pattern (no grouping folder under {parent_path}).
    photo_flat = EntityType(name="photo", file_pattern="{parent_path}/{slug}.md", shape="leaf")
    assert check_pattern_shape(photo_flat, [parent, photo_flat]) == ["pattern_cardinality_mismatch:missing_grouping_folder"]
    # add a grouping folder → clean
    photo_grouped = EntityType(name="photo", file_pattern="{parent_path}/photos/{slug}.md", shape="leaf")
    assert check_pattern_shape(photo_grouped, [parent, photo_grouped]) == []


@pytest.mark.parametrize(
    ("parent", "child"),
    [
        # A container whose ONLY card-n child is one kind is itself the grouping folder
        # (register → register_item): the child may sit flat, no `items/` needed.
        pytest.param(
            EntityType(
                name="register",
                file_pattern="{parent_path}/registers/{slug}/README.md",
                shape="container",
                children={"register_item": "0..n"},
            ),
            EntityType(name="register_item", file_pattern="{parent_path}/{n:04}-{slug}.md", shape="leaf"),
            id="sole-card-n-child-of-a-dedicated-container",
        ),
        pytest.param(
            EntityType(name="p", file_pattern="P/{id}/README.md", shape="container", children={"tl": "1"}),
            EntityType(name="tl", file_pattern="{parent_path}/tl.md", shape="leaf"),
            id="card-1-child",
        ),
    ],
)
def test_a_flat_child_pattern_passes(parent: EntityType, child: EntityType) -> None:
    assert check_pattern_shape(child, [parent, child]) == []


def test_update_child_to_flat_pattern_blocks_when_card_n(tmp_path: Path) -> None:
    _, ontology_router, _, _ = _setup(tmp_path)
    # register photo (grouped, valid) then album referencing it card-n
    asyncio.run(
        ontology_router.register(
            definition={"name": "photo", "file_pattern": "{parent_path}/photos/{slug}.md", "shape": "leaf", "when_to_use": "x"}
        )
    )
    asyncio.run(
        ontology_router.register(
            definition={"name": "clip", "file_pattern": "{parent_path}/clips/{slug}.md", "shape": "leaf", "when_to_use": "x"}
        )
    )
    # album mixes TWO card-n kinds, so each needs its own grouping folder.
    asyncio.run(
        ontology_router.register(
            definition={
                "name": "album",
                "file_pattern": "Albums/{id}/README.md",
                "shape": "container",
                "when_to_use": "x",
                "children": {"photo": "0..n", "clip": "0..n"},
            }
        )
    )
    # photo is now card-n; updating it to a FLAT pattern must block (D-5)
    with pytest.raises(A2KayError) as exc:
        asyncio.run(ontology_router.update(type_="photo", patch={"file_pattern": "{parent_path}/{slug}.md", "shape": "leaf"}))
    assert exc.value.code == "ontology_invalid"


def test_register_parent_before_child_is_allowed_and_warns(tmp_path: Path) -> None:
    _, ontology_router, graph_router, _ = _setup(tmp_path)
    # Registering a parent whose composition names a not-yet-registered child is
    # allowed (incremental authoring); the dangling reference surfaces as a warn.
    asyncio.run(
        ontology_router.register(
            definition={
                "name": "box",
                "file_pattern": "Boxes/{id}/README.md",
                "shape": "container",
                "when_to_use": "x",
                "children": {"ghost": "0..n"},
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


@pytest.mark.parametrize(
    ("schema", "expected"),
    [
        pytest.param(EntityType(name="note", file_pattern="Notes/{slug}.md", shape="leaf"), [], id="absent-shape-never-mismatches"),
        # shape: leaf on a container pattern (…/README.md).
        pytest.param(
            EntityType(name="area", file_pattern="Areas/{id}-{slug}/README.md", shape="leaf"),
            ["schema_shape_mismatch:declared=leaf inferred=container"],
            id="declared-shape-disagreeing-with-pattern-flagged",
        ),
    ],
)
def test_shape_mismatch_compares_the_declared_shape_with_the_pattern(schema: EntityType, expected: list[str]) -> None:
    assert check_shape_mismatch(schema) == expected


def test_shape_mismatch_surfaces_in_validate_vault(tmp_path: Path) -> None:
    schemas = {"area": EntityType(name="area", file_pattern="Areas/{id}-{slug}/README.md", shape="leaf")}
    graph = GraphStore.open(tmp_path / "g.sqlite")
    validation = ValidationService(schemas=schemas, ref_resolver=graph)
    graph_router = GraphRouter(graph=graph, validation=validation, vault=tmp_path)
    report = asyncio.run(graph_router.validate_vault())
    mismatch = [f for f in report.schema_findings if f.check == "schema_shape_mismatch"]
    assert any(f.type == "area" and f.severity == "warn" for f in mismatch)


# --- group 5: referential validation -----------------------------------------


def test_composition_unknown_type_warns_in_validate_vault_for_loaded_drift(tmp_path: Path) -> None:
    # Loaded (bootstrapped-style) drift is baselined to a warning, not a block.
    schemas = {
        "box": EntityType(
            name="box",
            file_pattern="Boxes/{id}/README.md",
            shape="container",
            children={"ghost": "0..n"},
        ),
    }
    graph = GraphStore.open(tmp_path / "g.sqlite")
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
            shape="container",
            children={"ghost": "0..n"},
        ),
    }
    findings = schema_findings(schemas)
    assert any(f.type_ == "box" and f.check == "composition_unknown_type" for f in findings)


def test_child_type_not_permitted_rejected(tmp_path: Path) -> None:
    entity, ontology_router, _, _layout = _setup(tmp_path)
    # a container type with an EMPTY composition
    asyncio.run(
        ontology_router.register(
            definition={"name": "box", "file_pattern": "Boxes/{id}/README.md", "shape": "container", "when_to_use": "x"}
        )
    )
    asyncio.run(entity.create(type_="box", id_="b1", title="B"))
    with pytest.raises(A2KayError) as exc:
        asyncio.run(entity.create(type_="decision", parent="b1", title="X"))
    assert exc.value.code == "child_type_not_permitted"


def test_the_refusal_names_where_the_child_can_go(tmp_path: Path) -> None:
    """Self-correcting, like `UnknownTypeError`'s `registered` set (a2kay-ryi).

    A refusal that only says no makes an agent guess. `decision` is composed by
    `project` and `research`, and neither the child nor the rejected parent
    declares that — it is read off every other type's composition (ADR 0027 D-2).
    """
    entity, ontology_router, _, _layout = _setup(tmp_path)
    asyncio.run(
        ontology_router.register(
            definition={"name": "box", "file_pattern": "Boxes/{id}/README.md", "shape": "container", "when_to_use": "x"}
        )
    )
    asyncio.run(entity.create(type_="box", id_="b1", title="B"))
    with pytest.raises(A2KayError) as exc:
        asyncio.run(entity.create(type_="decision", parent="b1", title="X"))
    assert exc.value.code == "child_type_not_permitted"
    assert exc.value.details == {"parent_type": "box", "child_type": "decision", "permitted": []}
    assert exc.value.hint == "a decision goes under: project, research"
    assert "project, research" in str(exc.value)


def test_a_child_no_type_composes_says_so(tmp_path: Path) -> None:
    """An empty `valid_parents` is a different answer from a wrong parent, and says so."""
    entity, ontology_router, _, _layout = _setup(tmp_path)
    asyncio.run(
        ontology_router.register(
            definition={"name": "box", "file_pattern": "Boxes/{id}/README.md", "shape": "container", "when_to_use": "x"}
        )
    )
    asyncio.run(
        ontology_router.register(
            definition={"name": "orphan", "file_pattern": "{parent_path}/orphans/{slug}.md", "shape": "leaf", "when_to_use": "x"}
        )
    )
    asyncio.run(entity.create(type_="box", id_="b1", title="B"))
    with pytest.raises(ChildTypeNotPermittedError) as exc:
        asyncio.run(entity.create(type_="orphan", parent="b1", title="X"))
    assert exc.value.hint == "no registered type composes orphan"
    assert "no registered type composes orphan" in str(exc.value)


def test_second_card1_child_rejected(tmp_path: Path) -> None:
    entity, _, _, _layout = _setup(tmp_path, companion=True)
    # project auto-emits its required card-1 timeline
    asyncio.run(entity.create(type_="project", id_="136", title="a2kay"))
    # a second timeline under the same project must be rejected on cardinality
    with pytest.raises(A2KayError) as exc:
        asyncio.run(entity.create(type_="timeline", parent="136", title="Extra"))
    assert exc.value.code == "cardinality_exceeded"
    assert exc.value.details == {"type": "timeline", "scope": "per_parent", "limit": 1, "parent_type": "project"}
