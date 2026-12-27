from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.schema import EntityType, FieldSpec, IdSpec, RouteSpec
from a2kay.core.typed_errors import OntologyInvalidError, UnknownTypeError
from a2kay.services.ontology_store import OntologyStore

if TYPE_CHECKING:
    from pathlib import Path


def _project() -> EntityType:
    return EntityType(
        id=IdSpec(type="number"),
        name="project",
        file_pattern="Projects/{id}-{slug}/README.md",
        shape="container",
        fields=(FieldSpec(name="id", required=True), FieldSpec(name="title")),
    )


def _timeline() -> EntityType:
    return EntityType(
        id=IdSpec(type="given"),
        name="timeline",
        file_pattern="{parent_path}/timeline.md",
        shape="leaf",
        parents=("project",),
    )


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
    assert set(fresh.names()) == {"project", "timeline", "ask", "profile"}  # + the core kinds (ADR 0037)
    assert fresh.get("project").file_pattern == "Projects/{id}-{slug}/README.md"
    assert fresh.get("project").fields[0].name == "id"
    assert fresh.get("timeline").parents == ("project",)


def test_file_pattern_collision_raises(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path)
    store.upsert(_project())
    clone = EntityType(id=IdSpec(type="number"), name="initiative", file_pattern="Projects/{id}-{slug}/README.md", shape="container")
    with pytest.raises(OntologyInvalidError, match="collision"):
        store.upsert(clone)


def test_upsert_same_kind_does_not_collide_with_self(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path)
    store.upsert(_project())
    # Re-upserting the same type with the same pattern is allowed (update).
    store.upsert(_project())
    assert "project" in store.names()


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
    assert exc.value.code == "unknown_type"


def test_get_unknown_raises(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path)
    with pytest.raises(UnknownTypeError) as exc:
        store.get("nope")
    assert exc.value.details["registered"] == []


def test_load_empty_dir_is_noop(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path / "missing")
    store.load()
    assert store.names() == ["ask", "profile"]  # an empty vault still has the core kinds (ADR 0037)


def test_when_to_use_round_trips(tmp_path: Path) -> None:
    """lean-ontology D-4: a type's ``when_to_use`` trigger survives dump→load."""
    schema = EntityType(
        id=IdSpec(type="number"),
        name="project",
        file_pattern="Projects/{id}-{slug}/README.md",
        shape="container",
        fields=(FieldSpec(name="title", required=True),),
        when_to_use="Track a delivery with a lifecycle and decisions.",
    )
    store = OntologyStore(dir_=tmp_path)
    store.upsert(schema)
    assert "when_to_use" in (tmp_path / "project.yml").read_text(encoding="utf-8")

    fresh = OntologyStore(dir_=tmp_path)
    fresh.load()
    assert fresh.get("project").when_to_use == "Track a delivery with a lifecycle and decisions."


def test_field_serializes_leanly(tmp_path: Path) -> None:
    """A plain field serializes without the removed form-metadata keys (S4)."""
    schema = EntityType(
        id=IdSpec(type="slug"),
        name="note",
        file_pattern="Notes/{slug}.md",
        shape="leaf",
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
    schema = EntityType(id=IdSpec(type="number"), name="area", file_pattern="Areas/{id}-{slug}/README.md", shape="container")
    store = OntologyStore(dir_=tmp_path)
    store.upsert(schema)
    assert "shape: container" in (tmp_path / "area.yml").read_text(encoding="utf-8")

    fresh = OntologyStore(dir_=tmp_path)
    fresh.load()
    assert fresh.get("area").shape == "container"


def test_nested_fields_round_trip(tmp_path: Path) -> None:
    """nested-field-validation: object/list[object] sub-fields survive load/dump."""
    schema = EntityType(
        id=IdSpec(type="number"),
        name="org",
        file_pattern="Orgs/{id}-{slug}/README.md",
        shape="container",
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
    stmt = next(f for f in fresh.get("org").fields if f.name == "statements")
    assert stmt.type == "list[object]"
    assert stmt.fields is not None
    sub = {f.name: f for f in stmt.fields}
    assert sub["content"].required is True
    assert sub["evidence"].type == "list[string]"


def test_flat_field_has_no_nested_fields(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path)
    store.upsert(
        EntityType(
            id=IdSpec(type="slug"),
            name="note",
            file_pattern="Notes/{slug}.md",
            shape="leaf",
            fields=(FieldSpec(name="title"),),
        )
    )
    fresh = OntologyStore(dir_=tmp_path)
    fresh.load()
    assert fresh.get("note").fields[0].fields is None


# --- the file stays the author's ---------------------------------------------
# `upsert` used to dump the model's plain dict over the file, so every comment a
# human wrote about their own type was deleted on the next write. That is the bug
# `81df908` fixed for frontmatter; it was still live here. `core/yaml_merge` is the
# fix, and these are its tests at the level the loss actually happened.

_COMMENTED = """\
# Notes are where anything unfiled lands.
name: note
id: {type: slug}
file_pattern: Notes/{slug}.md   # flat — the slug is the basename
shape: leaf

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

    store.upsert(EntityType(id=IdSpec(type="slug"), name="note", file_pattern="Notes/{slug}.md", shape="leaf", when_to_use="x"))

    assert "file_pattern: Notes/{slug}.md" in (tmp_path / "note.yml").read_text(encoding="utf-8")


def test_one_unparsable_file_does_not_hide_the_others(tmp_path: Path) -> None:
    """A YAML syntax error used to escape `load` and take the whole directory with
    it: every type unloadable because one file had a bad indent."""
    store = OntologyStore(dir_=tmp_path)
    store.upsert(_project())
    (tmp_path / "broken.yml").write_text("name: broken\n  bad: [indent\n", encoding="utf-8")

    fresh = OntologyStore(dir_=tmp_path)
    fresh.load()

    assert fresh.names() == ["ask", "profile", "project"]
    assert any("broken" in finding for finding in fresh.load_findings())


def test_a_file_edited_between_loads_is_read_again(tmp_path: Path) -> None:
    """Loads share one parse per file content: the same bytes in another vault cost nothing,
    and a hand edit is new content, so the next load sees it."""
    store = OntologyStore(dir_=tmp_path)
    store.upsert(_timeline())
    other = tmp_path / "other"
    other.mkdir()
    (other / "timeline.yml").write_bytes((tmp_path / "timeline.yml").read_bytes())
    twin = OntologyStore(dir_=other)
    twin.load()
    assert twin.get("timeline").shape == "leaf"

    path = tmp_path / "timeline.yml"
    path.write_text(path.read_text(encoding="utf-8").replace("shape: leaf", "shape: container"), encoding="utf-8")
    store.load()

    assert store.get("timeline").shape == "container"
    assert twin.get("timeline").shape == "leaf"


def _plugin_kind(name: str) -> EntityType:
    return EntityType(id=IdSpec(type="given"), name=name, file_pattern=f"{name}/{{id}}.md", shape="leaf")


def test_a_bare_name_finds_the_one_plugin_kind_that_has_it(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path)
    store.upsert(_plugin_kind("crm.contact"))
    assert store.get("contact").name == "crm.contact"
    assert store.get("crm.contact").name == "crm.contact"


def test_a_bare_name_two_plugins_share_is_refused_with_both(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path)
    store.upsert(_plugin_kind("crm.contact"))
    store.upsert(_plugin_kind("mail.contact"))
    with pytest.raises(UnknownTypeError) as exc:
        store.get("contact")
    assert exc.value.details["candidates"] == ["crm.contact", "mail.contact"]


def _kind_with(name: str, field: str, type_: str) -> EntityType:
    return EntityType(
        id=IdSpec(type="given"),
        name=name,
        file_pattern=f"{name}s/{{slug}}.md",
        shape="leaf",
        fields=(FieldSpec(name=field, type=type_),),
    )


def test_one_field_name_has_one_type_across_the_loaded_ontology(tmp_path: Path) -> None:
    """A field name is one thing everywhere: `decided_by` cannot be a string on a decision and a
    set of links on a requirement. The load refuses, and the message names both kinds."""
    OntologyStore(dir_=tmp_path).upsert(_kind_with("decision", "decided_by", "string"))
    (tmp_path / "requirement.yml").write_text(
        "name: requirement\nid: {type: slug}\nfile_pattern: requirements/{slug}.md\nshape: leaf\n"
        "fields:\n  - name: decided_by\n    type: set[link[person]]\n",
        encoding="utf-8",
    )

    with pytest.raises(OntologyInvalidError, match=r"decided_by.*(decision.*requirement|requirement.*decision)"):
        OntologyStore(dir_=tmp_path).load()


def test_a_field_may_be_a_link_to_different_kinds_or_a_string_with_a_different_enum(tmp_path: Path) -> None:
    """The type is the shape of the value: links to different kinds, and enums of different values, are one type."""
    store = OntologyStore(dir_=tmp_path)
    store.upsert(_kind_with("a", "ref", "link[person]"))
    store.upsert(_kind_with("b", "ref", "link[org]"))
    store.upsert(_kind_with("c", "state", "string"))
    store.upsert(_kind_with("d", "state", "enum[open < done]"))

    OntologyStore(dir_=tmp_path).load()


def test_registering_a_kind_whose_field_clashes_is_refused_and_writes_nothing(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path)
    store.upsert(_kind_with("decision", "decided_by", "link[person]"))

    with pytest.raises(OntologyInvalidError, match=r"decided_by"):
        store.upsert(_kind_with("requirement", "decided_by", "string"))

    assert not (tmp_path / "requirement.yml").exists()


@pytest.mark.parametrize(
    ("args", "verb", "problem"),
    [
        ({"type": "project", "where": {"status": "@live"}}, "find", None),
        ({"type": "project", "where": {"status!=": "done"}}, "find", None),
        ({"type": "ghost"}, "find", "ghost"),
        ({"type": "project", "where": {"phase": "x"}}, "find", "phase"),
        ({"type": "project", "where": {"status": "@open"}}, "find", "@open"),
        ({"type": "project"}, "create", "not a read verb"),
        ({"kinds": ["project"], "purpose": "both"}, "intro", None),
        ({"kind": "project"}, "intro", "singular kind"),
        ({"kinds": "project"}, "intro", "nonempty array"),
        ({"kinds": []}, "intro", "nonempty array"),
        ({"kinds": ["ghost"]}, "intro", "canonical registered"),
        ({"kinds": ["project"], "view": "stats"}, "intro", "mutually exclusive"),
        ({"group": "work"}, "intro", "requires plugin"),
        ({"view": "stats", "purpose": "both"}, "intro", "purpose requires"),
        ({"kinds": ["project"], "purpose": []}, "intro", "purpose requires"),
        ({"kinds": ["project"], "purpose": {"read": True}}, "intro", "purpose requires"),
    ],
)
def test_a_route_naming_what_the_ontology_lacks_is_a_load_finding(
    tmp_path: Path, args: dict[str, object], verb: str, problem: str | None
) -> None:
    """The closed world: a route naming a kind, field or class that is not there is a finding, not a silent miss."""
    status = FieldSpec(name="status", enum=("scoping", "done"), classes={"live": ("scoping",)})
    routed = _project().model_copy(
        update={"when_to_use": "x", "fields": (*_project().fields, status), "routes": (RouteSpec(ask="Live", verb=verb, args=args),)}
    )
    OntologyStore(dir_=tmp_path).upsert(routed)

    fresh = OntologyStore(dir_=tmp_path)
    fresh.load()

    findings = [f for f in fresh.load_findings() if f.startswith("project:route")]
    if problem is None:
        assert findings == []
    else:
        assert len(findings) == 1 and problem in findings[0], findings
