"""`parents:` declares where a kind may live; children are read off it (ADR 0042 item 14)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.meta_schema import validate_type_definition
from a2kay.core.schema import EntityType, children_of
from a2kay.services.ontology_store import OntologyStore

if TYPE_CHECKING:
    from pathlib import Path


def _kind(name: str, *parents: str) -> EntityType:
    return EntityType(name=name, file_pattern=f"{{parent_path}}/{name}s/{{slug}}.md", shape="leaf", parents=parents)


def test_children_of_reads_the_children_s_own_parents() -> None:
    project = EntityType(name="project", file_pattern="Projects/{id}-{slug}/README.md", shape="container")
    schemas = [project, _kind("decision", "project", "research"), _kind("note", "project"), _kind("photo", "album")]

    assert children_of("project", schemas) == ["decision", "note"]
    assert children_of("research", schemas) == ["decision"]
    assert children_of("nonexistent", schemas) == []


def test_a_kind_with_no_parents_lives_nowhere_but_the_root() -> None:
    thing = EntityType(name="thing", file_pattern="Things/{slug}.md", shape="leaf")

    assert thing.parents == ()
    assert children_of("thing", [thing]) == []


def test_the_old_relation_lists_are_reported_and_not_read() -> None:
    raw = {
        "name": "p",
        "file_pattern": "P/{id}/README.md",
        "shape": "container",
        "when_to_use": "A p.",
        "required_relations": [{"name": "timeline", "type": "timeline", "cardinality": "1"}],
    }

    assert any("parents" in r for r in validate_type_definition(raw))
    assert EntityType.model_validate(raw).parents == ()


def test_a_children_list_is_refused_with_where_it_went() -> None:
    raw = {
        "name": "project",
        "file_pattern": "Projects/{slug}/README.md",
        "shape": "container",
        "when_to_use": "A project.",
        "children": {"decision": "0..n"},
    }

    assert any("children" in r and "parents" in r for r in validate_type_definition(raw))


def test_parents_pass_the_meta_schema() -> None:
    raw = {
        "name": "decision",
        "file_pattern": "{parent_path}/decisions/{slug}.md",
        "shape": "leaf",
        "when_to_use": "A decision.",
        "parents": ["project"],
    }

    assert validate_type_definition(raw) == []
    assert validate_type_definition({**raw, "parents": "project"}) != []


def test_the_shipped_plugins_place_their_kinds_by_parents(tmp_path: Path) -> None:
    from a2kay.bootstrap.install import install_bootstrap  # noqa: PLC0415
    from a2kay.core.layout import VaultLayout  # noqa: PLC0415

    layout = VaultLayout.resolve("t", tmp_path / "vault", tmp_path / "cfg")
    layout.scaffold_config()
    install_bootstrap(layout, plugin="k")
    store = OntologyStore(dir_=layout.ontology_dir)
    store.load()

    assert store.load_findings() == []
    assert "decision" in children_of("project", store.schemas.values())
    assert store.get("decision").parents == ("project", "research")
    assert {f.name: f.type for f in store.get("person").fields}["profile"] == "link[profile]"
