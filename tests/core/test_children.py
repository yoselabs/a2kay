"""`children:` declares what a kind contains (strict-kind-fields).

The ontology spelled composition two ways, `required_relations` and `allowed_relations`,
and one-way-to-store-children made every child a file in the parent's folder. A kind now
lists the kinds it contains with a cardinality; a relation that is not a child is a link
field. The old keys are still read, and reported.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.meta_schema import validate_type_definition
from a2kay.core.schema import EntityType
from a2kay.services.ontology_store import OntologyStore

if TYPE_CHECKING:
    from pathlib import Path


def test_children_drive_composition() -> None:
    project = EntityType(
        name="project", file_pattern="Projects/{slug}/README.md", shape="container", children={"timeline": "1", "decision": "0..n"}
    )

    assert project.composition() == {"timeline": (1, 1, "timeline"), "decision": (0, None, "decision")}


def test_the_old_keys_are_reported_and_not_read() -> None:
    raw = {
        "name": "project",
        "file_pattern": "Projects/{slug}/README.md",
        "shape": "container",
        "when_to_use": "A project.",
        "required_relations": [{"name": "timeline", "type": "timeline", "cardinality": "1"}],
    }

    reasons = validate_type_definition(raw)

    assert any("children" in r for r in reasons)
    assert EntityType.model_validate(raw).composition() == {}


def test_children_pass_the_meta_schema() -> None:
    raw = {
        "name": "project",
        "file_pattern": "Projects/{slug}/README.md",
        "shape": "container",
        "when_to_use": "A project.",
        "children": {"timeline": "1"},
    }

    assert validate_type_definition(raw) == []


def test_a_bad_cardinality_is_a_finding() -> None:
    raw = {
        "name": "project",
        "file_pattern": "Projects/{slug}/README.md",
        "shape": "container",
        "when_to_use": "A project.",
        "children": {"timeline": "lots"},
    }

    assert validate_type_definition(raw) != []


def test_the_shipped_plugins_use_children(tmp_path: Path) -> None:
    from a2kay.bootstrap.install import install_bootstrap  # noqa: PLC0415
    from a2kay.core.layout import VaultLayout  # noqa: PLC0415

    layout = VaultLayout.resolve("t", tmp_path / "vault", tmp_path / "cfg")
    layout.scaffold_config()
    install_bootstrap(layout, plugin="k")
    store = OntologyStore(dir_=layout.ontology_dir)
    store.load()

    assert store.load_findings() == []
    assert store.get("project").composition()["decision"] == (0, None, "decision")
    assert {f.name: f.type for f in store.get("person").fields}["profile"] == "link[profile]"
