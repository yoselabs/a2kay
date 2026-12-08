"""Referential + pattern-shape validation (ADR 0027 D-5/D-6, change 1 groups 5-6)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest

from a2kay.core.schema import EntityType, IdSpec
from a2kay.core.typed_errors import A2KayError, ChildTypeNotPermittedError
from a2kay.routers.graph import GraphRouter
from a2kay.routers.ontology import OntologyRouter
from a2kay.services.graph.store import GraphStore
from a2kay.services.validation import ValidationService, check_pattern_shape, check_shape_mismatch, schema_findings
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path


def _setup(tmp_path: Path):
    v = build_vault(tmp_path)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    validation = ValidationService(schemas=ontology, ref_resolver=graph)
    entity = v.entity_router()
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


def test_child_pattern_without_grouping_folder_flagged() -> None:
    # A parent that holds MULTIPLE kinds needs each grouped into its own
    # folder so the kinds don't collide in the parent's directory.
    parent = EntityType(id=IdSpec(type="number"), name="album", file_pattern="Albums/{id}/README.md", shape="container")
    clip = EntityType(id=IdSpec(type="slug"), name="clip", file_pattern="{parent_path}/clips/{slug}.md", shape="leaf", parents=("album",))
    # a child but a FLAT pattern (no grouping folder under {parent_path}).
    photo_flat = EntityType(id=IdSpec(type="slug"), name="photo", file_pattern="{parent_path}/{slug}.md", shape="leaf", parents=("album",))
    assert check_pattern_shape(photo_flat, [parent, clip, photo_flat]) == ["pattern_cardinality_mismatch:missing_grouping_folder"]
    # add a grouping folder → clean
    photo_grouped = EntityType(
        id=IdSpec(type="slug"),
        name="photo",
        file_pattern="{parent_path}/photos/{slug}.md",
        shape="leaf",
        parents=("album",),
    )
    assert check_pattern_shape(photo_grouped, [parent, clip, photo_grouped]) == []


def test_the_sole_child_of_a_dedicated_container_may_sit_flat() -> None:
    # A container whose ONLY child kind is one kind is itself the grouping folder
    # (register → list_item): the child may sit flat, no `items/` needed.
    parent = EntityType(id=IdSpec(type="slug"), name="list", file_pattern="{parent_path}/lists/{slug}/README.md", shape="container")
    child = EntityType(
        id=IdSpec(type="number"),
        name="list_item",
        file_pattern="{parent_path}/{id:04}-{slug}.md",
        shape="leaf",
        parents=("list",),
    )
    assert check_pattern_shape(child, [parent, child]) == []


def test_update_child_to_flat_pattern_blocks_when_the_parent_holds_several_kinds(tmp_path: Path) -> None:
    _, ontology_router, _, _ = _setup(tmp_path)
    asyncio.run(
        ontology_router.register(
            definition={
                "name": "album",
                "file_pattern": "Albums/{id}/README.md",
                "id": {"type": "number"},
                "shape": "container",
                "when_to_use": "x",
            }
        )
    )
    # register photo and clip under album (grouped, valid)
    asyncio.run(
        ontology_router.register(
            definition={
                "name": "photo",
                "file_pattern": "{parent_path}/photos/{slug}.md",
                "id": {"type": "slug"},
                "shape": "leaf",
                "when_to_use": "x",
                "parents": ["album"],
            }
        )
    )
    asyncio.run(
        ontology_router.register(
            definition={
                "name": "clip",
                "file_pattern": "{parent_path}/clips/{slug}.md",
                "id": {"type": "slug"},
                "shape": "leaf",
                "when_to_use": "x",
                "parents": ["album"],
            }
        )
    )
    # album now holds TWO kinds, so each needs its own grouping folder; updating
    # photo to a FLAT pattern must block (D-5)
    with pytest.raises(A2KayError) as exc:
        asyncio.run(ontology_router.update(type_="photo", patch={"file_pattern": "{parent_path}/{slug}.md", "shape": "leaf"}))
    assert exc.value.code == "ontology_invalid"


def test_register_child_before_parent_is_allowed_and_warns(tmp_path: Path) -> None:
    _, ontology_router, graph_router, _ = _setup(tmp_path)
    # Registering a child whose parents name a not-yet-registered kind is
    # allowed (incremental authoring); the dangling reference surfaces as a warn.
    asyncio.run(
        ontology_router.register(
            definition={
                "name": "page",
                "file_pattern": "{parent_path}/pages/{slug}.md",
                "id": {"type": "slug"},
                "shape": "leaf",
                "when_to_use": "x",
                "parents": ["ghost"],
            }
        )
    )
    report = asyncio.run(graph_router.validate_vault())
    unknown = [f for f in report.schema_findings if f.check == "composition_unknown_type"]
    assert any(f.type == "page" and "ghost" in f.reason and f.severity == "warn" for f in unknown)


# --- shape↔pattern consistency (shape-and-convert, D-2) ----------------------


def test_declared_shape_agreeing_with_pattern_is_clean() -> None:
    container = EntityType(id=IdSpec(type="number"), name="area", file_pattern="Areas/{id}-{slug}/README.md", shape="container")
    leaf = EntityType(id=IdSpec(type="slug"), name="note", file_pattern="Notes/{slug}.md", shape="leaf")
    assert check_shape_mismatch(container) == []
    assert check_shape_mismatch(leaf) == []


@pytest.mark.parametrize(
    ("schema", "expected"),
    [
        pytest.param(
            EntityType(id=IdSpec(type="slug"), name="note", file_pattern="Notes/{slug}.md", shape="leaf"),
            [],
            id="absent-shape-never-mismatches",
        ),
        # shape: leaf on a container pattern (…/README.md).
        pytest.param(
            EntityType(id=IdSpec(type="number"), name="area", file_pattern="Areas/{id}-{slug}/README.md", shape="leaf"),
            ["schema_shape_mismatch:declared=leaf inferred=container"],
            id="declared-shape-disagreeing-with-pattern-flagged",
        ),
    ],
)
def test_shape_mismatch_compares_the_declared_shape_with_the_pattern(schema: EntityType, expected: list[str]) -> None:
    assert check_shape_mismatch(schema) == expected


def test_registering_a_kind_whose_shape_its_pattern_contradicts_is_refused(tmp_path: Path) -> None:
    """ADR 0052: a kind-authoring error is refused where the kind is written, not reported later."""
    _, ontology_router, _, _ = _setup(tmp_path)
    definition: dict[str, object] = {
        "name": "area",
        "file_pattern": "Areas/{id}/README.md",
        "id": {"type": "number"},
        "shape": "leaf",
        "when_to_use": "x",
    }
    with pytest.raises(A2KayError) as exc:
        asyncio.run(ontology_router.register(definition=definition))
    assert exc.value.code == "ontology_invalid"
    assert "schema_shape_mismatch" in str(exc.value)


def test_shape_mismatch_surfaces_in_validate_vault(tmp_path: Path) -> None:
    schemas = {"area": EntityType(id=IdSpec(type="number"), name="area", file_pattern="Areas/{id}-{slug}/README.md", shape="leaf")}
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
        "page": EntityType(
            id=IdSpec(type="slug"),
            name="page",
            file_pattern="{parent_path}/pages/{slug}.md",
            shape="leaf",
            parents=("ghost",),
        ),
    }
    graph = GraphStore.open(tmp_path / "g.sqlite")
    validation = ValidationService(schemas=schemas, ref_resolver=graph)
    graph_router = GraphRouter(graph=graph, validation=validation, vault=tmp_path)
    report = asyncio.run(graph_router.validate_vault())
    unknown = [f for f in report.schema_findings if f.check == "composition_unknown_type"]
    assert any(f.type == "page" and "ghost" in f.reason and f.severity == "warn" for f in unknown)


def test_schema_findings_pure_unknown_type() -> None:
    schemas = {
        "page": EntityType(
            id=IdSpec(type="slug"),
            name="page",
            file_pattern="{parent_path}/pages/{slug}.md",
            shape="leaf",
            parents=("ghost",),
        ),
    }
    findings = schema_findings(schemas)
    assert any(f.type_ == "page" and f.check == "composition_unknown_type" for f in findings)


def test_child_type_not_permitted_rejected(tmp_path: Path) -> None:
    entity, ontology_router, _, _layout = _setup(tmp_path)
    # a container type no `decision` names as a parent
    asyncio.run(
        ontology_router.register(
            definition={
                "name": "box",
                "file_pattern": "Boxes/{id}/README.md",
                "id": {"type": "slug"},
                "shape": "container",
                "when_to_use": "x",
            }
        )
    )
    asyncio.run(entity.create(type_="box", id_="b1", title="B"))
    with pytest.raises(A2KayError) as exc:
        asyncio.run(entity.create(type_="decision", parent="b1", title="X", body="Notes.\n"))
    assert exc.value.code == "child_type_not_permitted"


def test_the_refusal_names_where_the_child_can_go(tmp_path: Path) -> None:
    """Self-correcting, like `UnknownTypeError`'s `registered` set (a2kay-ryi).

    A refusal that only says no makes an agent guess. `decision` is composed by
    `project` and `research`: the child's own `parents` name them (ADR 0042 item 14).
    """
    entity, ontology_router, _, _layout = _setup(tmp_path)
    asyncio.run(
        ontology_router.register(
            definition={
                "name": "box",
                "file_pattern": "Boxes/{id}/README.md",
                "id": {"type": "slug"},
                "shape": "container",
                "when_to_use": "x",
            }
        )
    )
    asyncio.run(entity.create(type_="box", id_="b1", title="B"))
    with pytest.raises(A2KayError) as exc:
        asyncio.run(entity.create(type_="decision", parent="b1", title="X", body="Notes.\n"))
    assert exc.value.code == "child_type_not_permitted"
    assert exc.value.details == {"parent_type": "box", "child_type": "decision", "permitted": []}
    assert exc.value.hint == "a decision goes under: project, research"
    assert "project, research" in str(exc.value)


def test_a_child_no_type_composes_says_so(tmp_path: Path) -> None:
    """A kind with no `parents` is a different answer from a wrong parent, and says so."""
    entity, ontology_router, _, _layout = _setup(tmp_path)
    asyncio.run(
        ontology_router.register(
            definition={
                "name": "box",
                "file_pattern": "Boxes/{id}/README.md",
                "id": {"type": "slug"},
                "shape": "container",
                "when_to_use": "x",
            }
        )
    )
    asyncio.run(
        ontology_router.register(
            definition={
                "name": "orphan",
                "file_pattern": "{parent_path}/orphans/{slug}.md",
                "id": {"type": "slug"},
                "shape": "leaf",
                "when_to_use": "x",
            }
        )
    )
    asyncio.run(entity.create(type_="box", id_="b1", title="B"))
    with pytest.raises(ChildTypeNotPermittedError) as exc:
        asyncio.run(entity.create(type_="orphan", parent="b1", title="X"))
    assert exc.value.hint == "orphan declares no parents"
    assert "orphan declares no parents" in str(exc.value)


def test_a_new_kind_lives_under_a_kernel_kind_without_editing_it(tmp_path: Path) -> None:
    """The child names its parent (ADR 0042 item 14): `project` is never touched."""
    entity, ontology_router, _, _layout = _setup(tmp_path)
    asyncio.run(
        ontology_router.register(
            definition={
                "name": "deal",
                "file_pattern": "{parent_path}/deals/{slug}.md",
                "id": {"type": "slug"},
                "shape": "leaf",
                "when_to_use": "x",
                "parents": ["project"],
            }
        )
    )
    asyncio.run(entity.create(type_="project", id_="136", title="a2kay", body="Notes.\n"))
    out = asyncio.run(entity.create(type_="deal", parent="136", title="Pilot"))
    assert out.ref == "deal/pilot"


def test_a_link_by_a_name_two_entities_answer_to_is_ambiguous_with_both_candidates_in_validate_vault(tmp_path: Path) -> None:
    from tests._helpers import run  # noqa: PLC0415

    entity, _, graph_router, _ = _setup(tmp_path)
    run(entity.create(type_="person", id_="51", title="Acme", body="A person.\n"))
    run(entity.create(type_="project", id_="1", title="Harbor", body="See [[Acme]].\n"))
    run(entity.create(type_="project", id_="50", title="Acme", body="A project.\n"))  # the name is now ambiguous

    (row,) = asyncio.run(graph_router.validate_vault()).broken_refs

    assert (row.source_uri, row.link_text, row.reason) == ("kay://entity/project/1", "Acme", "ambiguous")
    assert row.candidates == ["person/51", "project/50"]
