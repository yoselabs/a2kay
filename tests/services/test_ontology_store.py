from __future__ import annotations

from pathlib import Path

import pytest

from a2kay.core.schema import FieldSpec, KindSchema, RelationSpec
from a2kay.core.typed_errors import (
    FilePatternCollisionError,
    NotFoundError,
    TemplateMissingError,
)
from a2kay.services.ontology_store import OntologyStore, ontology_dir_for


def _project() -> KindSchema:
    return KindSchema(
        name="project",
        file_pattern="Projects/{id}-{slug}/README.md",
        fields=(FieldSpec(name="id", required=True), FieldSpec(name="title")),
        required_relations=(RelationSpec(name="timeline", kind="timeline", cardinality="1"),),
    )


def _timeline() -> KindSchema:
    return KindSchema(name="timeline", file_pattern="{parent_path}/timeline.md")


def test_upsert_persists_yaml(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path)
    store.upsert(_project())
    assert (tmp_path / "project.yml").exists()


def test_load_restores_schemas(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path)
    store.upsert(_project())
    store.upsert(_timeline())

    fresh = OntologyStore(dir_=tmp_path)
    fresh.load()
    assert set(fresh.names()) == {"project", "timeline"}
    assert fresh.get("project").file_pattern == "Projects/{id}-{slug}/README.md"
    assert fresh.get("project").fields[0].name == "id"
    assert fresh.get("project").required_relations[0].kind == "timeline"


def test_file_pattern_collision_raises(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path)
    store.upsert(_project())
    clone = KindSchema(name="initiative", file_pattern="Projects/{id}-{slug}/README.md")
    with pytest.raises(FilePatternCollisionError, match="collision"):
        store.upsert(clone)


def test_upsert_same_kind_does_not_collide_with_self(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path)
    store.upsert(_project())
    # Re-upserting the same kind with the same pattern is allowed (update).
    store.upsert(_project())
    assert "project" in store.names()


def test_template_missing_raises(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path)
    schema = KindSchema(name="x", file_pattern="X/{slug}.md", template="x.md")
    with pytest.raises(TemplateMissingError, match="template not found"):
        store.upsert(schema)


def test_template_relative_resolves_against_templates_dir(tmp_path: Path) -> None:
    (tmp_path / "templates").mkdir()
    (tmp_path / "templates" / "x.md").write_text("hello", encoding="utf-8")
    ontology = tmp_path / "ontology"
    ontology.mkdir()
    store = OntologyStore(dir_=ontology)
    store.upsert(KindSchema(name="x", file_pattern="X/{slug}.md", template="x.md"))


def test_delete_removes_file_and_state(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path)
    store.upsert(_project())
    store.delete("project")
    assert "project" not in store.names()
    assert not (tmp_path / "project.yml").exists()


def test_delete_unknown_raises(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path)
    with pytest.raises(NotFoundError):
        store.delete("nope")


def test_ontology_dir_resolves_under_config_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("A2KIT_CONFIG_HOME", str(tmp_path))
    target = ontology_dir_for("kay-test")
    assert target == tmp_path / "a2kay" / "kay-test" / "ontology"


def test_get_unknown_raises(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path)
    with pytest.raises(NotFoundError):
        store.get("nope")


def test_load_empty_dir_is_noop(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path / "missing")
    store.load()
    assert store.names() == []


def test_form_metadata_round_trips(tmp_path: Path) -> None:
    schema = KindSchema(
        name="project",
        file_pattern="Projects/{id}-{slug}/README.md",
        fields=(
            FieldSpec(name="title", required=True),
            FieldSpec(name="status", description="Lifecycle state", widget_hint="select"),
        ),
        display_priority=("title", "status"),
    )
    store = OntologyStore(dir_=tmp_path)
    store.upsert(schema)

    fresh = OntologyStore(dir_=tmp_path)
    fresh.load()
    loaded = fresh.get("project")
    assert loaded.display_priority == ("title", "status")
    status = next(f for f in loaded.fields if f.name == "status")
    assert status.description == "Lifecycle state"
    assert status.widget_hint == "select"


def test_field_without_form_metadata_is_tolerated(tmp_path: Path) -> None:
    schema = KindSchema(
        name="note",
        file_pattern="Notes/{slug}.md",
        fields=(FieldSpec(name="id", required=True),),
    )
    store = OntologyStore(dir_=tmp_path)
    store.upsert(schema)
    # Plain fields serialize without null description/widget_hint keys.
    yaml_text = (tmp_path / "note.yml").read_text(encoding="utf-8")
    assert "description" not in yaml_text
    assert "widget_hint" not in yaml_text
    assert "display_priority" not in yaml_text

    fresh = OntologyStore(dir_=tmp_path)
    fresh.load()
    field = fresh.get("note").fields[0]
    assert field.description is None
    assert field.widget_hint is None


def test_declared_shape_round_trips(tmp_path: Path) -> None:
    schema = KindSchema(name="area", file_pattern="Areas/{id}-{slug}/README.md", shape="container")
    store = OntologyStore(dir_=tmp_path)
    store.upsert(schema)
    assert "shape: container" in (tmp_path / "area.yml").read_text(encoding="utf-8")

    fresh = OntologyStore(dir_=tmp_path)
    fresh.load()
    assert fresh.get("area").shape == "container"


def test_absent_shape_loads_as_none_and_infers(tmp_path: Path) -> None:
    schema = KindSchema(name="note", file_pattern="Notes/{slug}.md")
    store = OntologyStore(dir_=tmp_path)
    store.upsert(schema)
    # No shape declared → not emitted.
    assert "shape:" not in (tmp_path / "note.yml").read_text(encoding="utf-8")

    fresh = OntologyStore(dir_=tmp_path)
    fresh.load()
    loaded = fresh.get("note")
    assert loaded.shape is None
    assert loaded.effective_shape() == "leaf"
