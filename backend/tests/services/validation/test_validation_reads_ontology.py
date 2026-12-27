"""Validation reads the ontology it was given, live — no second copy to keep in sync."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.entity import Entity
from a2kay.core.schema import EntityType, FieldSpec, IdSpec
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService

if TYPE_CHECKING:
    from pathlib import Path


def test_a_kind_registered_after_construction_is_validated(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path)
    store.load()
    validation = ValidationService(schemas=store)

    store.upsert(
        EntityType(
            id=IdSpec(type="slug"),
            name="note",
            file_pattern="Notes/{slug}.md",
            shape="leaf",
            fields=(FieldSpec(name="title", required=True),),
        )
    )

    result = validation.validate_entity(Entity(type="note", fields={}, body=""))
    assert [f.check for f in result.errors] == ["required_field"]


def test_a_changed_kind_is_validated_as_it_is_now(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path)
    store.load()
    store.upsert(
        EntityType(
            id=IdSpec(type="slug"),
            name="note",
            file_pattern="Notes/{slug}.md",
            shape="leaf",
            fields=(FieldSpec(name="title"),),
        )
    )
    validation = ValidationService(schemas=store)
    assert validation.validate_entity(Entity(type="note", fields={}, body="")).errors == ()

    (tmp_path / "note.yml").write_text(
        "name: note\nid: {type: slug}\nfile_pattern: Notes/{slug}.md\nshape: leaf\nwhen_to_use: x\n"
        "fields:\n  - name: title\n    required: true\n",
        encoding="utf-8",
    )
    store.load()

    assert [f.check for f in validation.validate_entity(Entity(type="note", fields={}, body="")).errors] == ["required_field"]


def test_a_deleted_kind_is_unknown(tmp_path: Path) -> None:
    store = OntologyStore(dir_=tmp_path)
    store.load()
    store.upsert(EntityType(id=IdSpec(type="slug"), name="note", file_pattern="Notes/{slug}.md", shape="leaf"))
    validation = ValidationService(schemas=store)
    store.delete("note")
    assert validation.schema_for("note") is None
