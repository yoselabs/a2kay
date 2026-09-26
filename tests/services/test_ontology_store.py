from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.schema import EntityType, FieldSpec, RelationSpec
from a2kay.core.typed_errors import (
    FilePatternCollisionError,
    TemplateMissingError,
    UnknownTypeError,
)
from a2kay.services.ontology_store import OntologyStore, ontology_dir_for

if TYPE_CHECKING:
    from pathlib import Path


def _project() -> EntityType:
    return EntityType(
        name="project",
        file_pattern="Projects/{id}-{slug}/README.md",
        fields=(FieldSpec(name="id", required=True), FieldSpec(name="title")),
        required_relations=(RelationSpec(name="timeline", type_="timeline", cardinality="1"),),
    )


def _timeline() -> EntityType:
    return EntityType(name="timeline", file_pattern="{parent_path}/timeline.md")


def test_upsert_persists_yaml(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path)
    store.upsert(_project())
    assert (tmp_path / "project.yml").exists()


def test_interrupted_persist_leaves_prior_definition_intact(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = OntologyStore(dir_=tmp_path)
    store.upsert(_project())
    target = tmp_path / "project.yml"
    before = target.read_text(encoding="utf-8")
    assert before.strip()  # sanity: a real definition is on disk

    def boom(*_args: object, **_kwargs: object) -> dict:
        msg = "render failed"
        raise RuntimeError(msg)

    # The render is now the model's own `model_dump` — the point of the test is
    # unchanged: `_persist` renders to a string BEFORE it touches the file, so a
    # render that raises can never truncate the definition already on disk.
    monkeypatch.setattr(EntityType, "model_dump", boom)
    with pytest.raises(RuntimeError, match="render failed"):
        store.upsert(_project())

    # the render failed, so the existing file must be byte-for-byte intact (not truncated)
    assert target.read_text(encoding="utf-8") == before


def test_load_restores_schemas(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path)
    store.upsert(_project())
    store.upsert(_timeline())

    fresh = OntologyStore(dir_=tmp_path)
    fresh.load()
    assert set(fresh.names()) == {"project", "timeline", "profile"}  # + the core kind (ADR 0037)
    assert fresh.get("project").file_pattern == "Projects/{id}-{slug}/README.md"
    assert fresh.get("project").fields[0].name == "id"
    assert fresh.get("project").required_relations[0].type_ == "timeline"


def test_file_pattern_collision_raises(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path)
    store.upsert(_project())
    clone = EntityType(name="initiative", file_pattern="Projects/{id}-{slug}/README.md")
    with pytest.raises(FilePatternCollisionError, match="collision"):
        store.upsert(clone)


def test_upsert_same_kind_does_not_collide_with_self(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path)
    store.upsert(_project())
    # Re-upserting the same type with the same pattern is allowed (update).
    store.upsert(_project())
    assert "project" in store.names()


def test_template_missing_raises(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path)
    schema = EntityType(name="x", file_pattern="X/{slug}.md", template="x.md")
    with pytest.raises(TemplateMissingError, match="template not found"):
        store.upsert(schema)


def test_template_relative_resolves_against_templates_dir(tmp_path: Path) -> None:
    (tmp_path / "templates").mkdir()
    (tmp_path / "templates" / "x.md").write_text("hello", encoding="utf-8")
    ontology = tmp_path / "ontology"
    ontology.mkdir()
    store = OntologyStore(dir_=ontology)
    store.upsert(EntityType(name="x", file_pattern="X/{slug}.md", template="x.md"))


def test_delete_removes_file_and_state(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path)
    store.upsert(_project())
    store.delete("project")
    assert "project" not in store.names()
    assert not (tmp_path / "project.yml").exists()


def test_delete_unknown_raises(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path)
    with pytest.raises(UnknownTypeError) as exc:
        store.delete("nope")
    assert exc.value.details["reason"] == "unknown_type"


def test_ontology_dir_resolves_under_config_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("A2KAY_CONFIG_HOME", str(tmp_path))
    target = ontology_dir_for("kay-test")
    assert target == tmp_path / "a2kay" / "kay-test" / "ontology"


def test_get_unknown_raises(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path)
    with pytest.raises(UnknownTypeError) as exc:
        store.get("nope")
    assert exc.value.details["registered"] == []


def test_load_empty_dir_is_noop(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path / "missing")
    store.load()
    assert store.names() == ["profile"]  # an empty vault still has the core kind (ADR 0037)


def test_when_to_use_round_trips(tmp_path: Path) -> None:
    """lean-ontology D-4: a type's ``when_to_use`` trigger survives dump→load."""
    schema = EntityType(
        name="project",
        file_pattern="Projects/{id}-{slug}/README.md",
        fields=(FieldSpec(name="title", required=True),),
        when_to_use="Track a delivery with a lifecycle and decisions.",
    )
    store = OntologyStore(dir_=tmp_path)
    store.upsert(schema)
    assert "when_to_use" in (tmp_path / "project.yml").read_text(encoding="utf-8")

    fresh = OntologyStore(dir_=tmp_path)
    fresh.load()
    assert fresh.get("project").when_to_use == "Track a delivery with a lifecycle and decisions."


def test_projection_round_trips(tmp_path: Path) -> None:
    """attachment-projection D-1: a declared ``projection`` survives dump→load."""
    from a2kay.core.schema import ProjectionSpec  # noqa: PLC0415

    schema = EntityType(
        name="artifact",
        file_pattern="Artifacts/{slug}.md",
        when_to_use="A produced deliverable projected from a raw source.",
        projection=ProjectionSpec(source_role="source"),
    )
    store = OntologyStore(dir_=tmp_path)
    store.upsert(schema)
    assert "projection" in (tmp_path / "artifact.yml").read_text(encoding="utf-8")

    fresh = OntologyStore(dir_=tmp_path)
    fresh.load()
    loaded = fresh.get("artifact")
    assert loaded.projection is not None
    assert loaded.projection.source_role == "source"


def test_no_projection_loads_as_non_projecting(tmp_path: Path) -> None:
    """A type without a ``projection`` block loads with ``projection is None``."""
    store = OntologyStore(dir_=tmp_path)
    store.upsert(_timeline())
    fresh = OntologyStore(dir_=tmp_path)
    fresh.load()
    assert fresh.get("timeline").projection is None


def test_field_serializes_leanly(tmp_path: Path) -> None:
    """A plain field serializes without the removed form-metadata keys (S4)."""
    schema = EntityType(
        name="note",
        file_pattern="Notes/{slug}.md",
        fields=(FieldSpec(name="id", required=True),),
    )
    store = OntologyStore(dir_=tmp_path)
    store.upsert(schema)
    yaml_text = (tmp_path / "note.yml").read_text(encoding="utf-8")
    assert "description" not in yaml_text
    assert "widget_hint" not in yaml_text
    assert "display_priority" not in yaml_text

    fresh = OntologyStore(dir_=tmp_path)
    fresh.load()
    field = fresh.get("note").fields[0]
    assert not hasattr(field, "description")
    assert not hasattr(field, "widget_hint")


def test_declared_shape_round_trips(tmp_path: Path) -> None:
    schema = EntityType(name="area", file_pattern="Areas/{id}-{slug}/README.md", shape="container")
    store = OntologyStore(dir_=tmp_path)
    store.upsert(schema)
    assert "shape: container" in (tmp_path / "area.yml").read_text(encoding="utf-8")

    fresh = OntologyStore(dir_=tmp_path)
    fresh.load()
    assert fresh.get("area").shape == "container"


def test_absent_shape_loads_as_none_and_infers(tmp_path: Path) -> None:
    schema = EntityType(name="note", file_pattern="Notes/{slug}.md")
    store = OntologyStore(dir_=tmp_path)
    store.upsert(schema)
    # No shape declared → not emitted.
    assert "shape:" not in (tmp_path / "note.yml").read_text(encoding="utf-8")

    fresh = OntologyStore(dir_=tmp_path)
    fresh.load()
    loaded = fresh.get("note")
    assert loaded.shape is None
    assert loaded.effective_shape() == "leaf"


def test_nested_fields_round_trip(tmp_path: Path) -> None:
    """nested-field-validation: object/list[object] sub-fields survive load/dump."""
    schema = EntityType(
        name="company",
        file_pattern="Companies/{id}-{slug}/README.md",
        fields=(
            FieldSpec(
                name="statements",
                type="list[object]",
                fields=(
                    FieldSpec(name="content", type="string", required=True),
                    FieldSpec(name="link", type="string"),
                    FieldSpec(name="evidence", type="list[string]"),
                ),
            ),
        ),
    )
    store = OntologyStore(dir_=tmp_path)
    store.upsert(schema)

    fresh = OntologyStore(dir_=tmp_path)
    fresh.load()
    stmt = next(f for f in fresh.get("company").fields if f.name == "statements")
    assert stmt.type == "list[object]"
    assert stmt.fields is not None
    sub = {f.name: f for f in stmt.fields}
    assert sub["content"].required is True
    assert sub["evidence"].type == "list[string]"


def test_flat_field_has_no_nested_fields(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path)
    store.upsert(EntityType(name="note", file_pattern="Notes/{slug}.md", fields=(FieldSpec(name="title"),)))
    fresh = OntologyStore(dir_=tmp_path)
    fresh.load()
    assert fresh.get("note").fields[0].fields is None


def test_supports_statements_injects_field_and_round_trips(tmp_path: Path) -> None:
    """statement-primitive: the flag injects the canonical field; yml persists only the flag."""
    store = OntologyStore(dir_=tmp_path)
    store.upsert(EntityType(name="company", file_pattern="Companies/{id}-{slug}/README.md", supports_statements=True))

    # injected in memory
    stmt = next((f for f in store.get("company").fields if f.name == "statements"), None)
    assert stmt is not None and stmt.type == "list[object]"
    assert any(sf.name == "content" and sf.required for sf in (stmt.fields or ()))

    # persisted as flag, NOT as a nested block
    ytext = (tmp_path / "company.yml").read_text(encoding="utf-8")
    assert "supports_statements: true" in ytext
    assert "evidence" not in ytext  # the nested shape lives only in code

    # reload re-injects
    fresh = OntologyStore(dir_=tmp_path)
    fresh.load()
    assert any(f.name == "statements" for f in fresh.get("company").fields)


def test_no_flag_means_no_statements_field(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path)
    store.upsert(EntityType(name="note", file_pattern="Notes/{slug}.md"))
    assert not any(f.name == "statements" for f in store.get("note").fields)
    assert "supports_statements" not in (tmp_path / "note.yml").read_text(encoding="utf-8")


# --- the file stays the author's ---------------------------------------------
# `upsert` used to dump the model's plain dict over the file, so every comment a
# human wrote about their own type was deleted on the next write. That is the bug
# `81df908` fixed for frontmatter; it was still live here. `core/yaml_merge` is the
# fix, and these are its tests at the level the loss actually happened.

_COMMENTED = """\
# Notes are where anything unfiled lands.
name: note
file_pattern: Notes/{slug}.md   # flat — the slug is the basename

when_to_use: Anything without a better home.
fields:
    -   name: title
        # shown in every listing
        type: string
        required: true
"""


def _with_document(tmp_path: Path, text: str = _COMMENTED) -> OntologyStore:
    (tmp_path / "note.yml").write_text(text, encoding="utf-8")
    store = OntologyStore(dir_=tmp_path)
    store.load()
    return store


def test_upsert_keeps_the_comments_the_author_wrote(tmp_path: Path) -> None:
    store = _with_document(tmp_path)

    store.upsert(store.get("note"))

    written = (tmp_path / "note.yml").read_text(encoding="utf-8")
    assert "# Notes are where anything unfiled lands." in written
    assert "# flat — the slug is the basename" in written
    assert "# shown in every listing" in written


def test_a_changed_value_lands_without_taking_the_comments_with_it(tmp_path: Path) -> None:
    store = _with_document(tmp_path)

    store.upsert(store.get("note").model_copy(update={"when_to_use": "A thought with nowhere else to go."}))

    written = (tmp_path / "note.yml").read_text(encoding="utf-8")
    assert "A thought with nowhere else to go." in written
    assert "# Notes are where anything unfiled lands." in written


def test_a_first_write_has_no_document_to_preserve(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path)

    store.upsert(_project())

    assert "name: project" in (tmp_path / "project.yml").read_text(encoding="utf-8")


def test_an_unparsable_file_is_replaced_rather_than_blocking_the_write(tmp_path: Path) -> None:
    """A file this store cannot parse has no structure worth merging into, and
    refusing to write would leave the type unregisterable until a human fixed a file
    they may not have written."""
    store = _with_document(tmp_path, text="name: note\n  bad: [indent\n")

    store.upsert(EntityType(name="note", file_pattern="Notes/{slug}.md", when_to_use="x"))

    assert "file_pattern: Notes/{slug}.md" in (tmp_path / "note.yml").read_text(encoding="utf-8")


def test_one_unparsable_file_does_not_hide_the_others(tmp_path: Path) -> None:
    """A YAML syntax error used to escape `load` and take the whole directory with
    it: every type unloadable because one file had a bad indent."""
    store = OntologyStore(dir_=tmp_path)
    store.upsert(_project())
    (tmp_path / "broken.yml").write_text("name: broken\n  bad: [indent\n", encoding="utf-8")

    fresh = OntologyStore(dir_=tmp_path)
    fresh.load()

    assert fresh.names() == ["profile", "project"]
    assert any("broken" in finding for finding in fresh.load_findings())
