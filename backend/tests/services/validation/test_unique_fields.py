"""A kind may declare fields no two of its entities share (ontology-v2: one source per URL).

Both stores answer the same way (AGENTS.md §2: two backends, one surface).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.meta_schema import validate_type_definition
from a2kay.core.schema import EntityType, IdSpec
from a2kay.core.typed_errors import A2KayError
from a2kay.core.uri import ref as entity_ref
from a2kay.services.entity.memory import MemoryEntityStore
from a2kay.services.entity.store import duplicate_value
from a2kay.services.files.store import VaultEntityStore
from a2kay.services.validation import ValidationService
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.services.entity.store import EntityStore

_URL = "https://example.com/report"


@pytest.fixture(params=["vault", "memory"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> EntityStore:
    v = build_vault(tmp_path)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    if request.param == "vault":
        return VaultEntityStore(
            vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance=v.instance
        )
    return MemoryEntityStore(ontology=v.ontology, validation=validation)


def test_a_second_source_with_the_same_url_is_refused(store: EntityStore) -> None:
    first = store.create("source", fields={"title": "Report", "url": _URL}).entity
    with pytest.raises(A2KayError) as exc:
        store.create("source", fields={"title": "Report again", "url": _URL})
    assert exc.value.code == "duplicate_value"
    assert exc.value.details["existing"] == str(first.ref)


def test_moving_a_source_onto_another_url_is_refused(store: EntityStore) -> None:
    store.create("source", fields={"title": "Report", "url": _URL})
    other = store.create("source", fields={"title": "Other", "url": "https://example.com/other"}).entity
    with pytest.raises(A2KayError) as exc:
        store.save(other.ref, fields={"url": _URL})
    assert exc.value.code == "duplicate_value"


def test_saving_a_source_keeps_its_own_url(store: EntityStore) -> None:
    source = store.create("source", fields={"title": "Report", "url": _URL}).entity
    assert store.save(source.ref, fields={"note": "read twice"}).changed


def test_sources_without_a_url_do_not_collide(store: EntityStore) -> None:
    store.create("source", fields={"title": "A"})
    store.create("source", fields={"title": "B"})


def test_meta_schema_refuses_a_unique_field_the_kind_lacks() -> None:
    raw: dict[str, object] = {
        "name": "s",
        "file_pattern": "S/{slug}.md",
        "id": {"type": "slug"},
        "shape": "leaf",
        "when_to_use": "x",
        "fields": [{"name": "title"}],
        "unique": ["url"],
    }
    assert any("url" in r for r in validate_type_definition(raw))


# --- a compound group: fields that together name one thing (ADR 0090) -----------------------------

_NOTE = EntityType(id=IdSpec(type="slug"), name="note", file_pattern="Notes/{slug}.md", shape="leaf", unique=("url", ("title", "about")))


def _held(*rows: dict[str, str]):
    """The entities of the kind a store would answer with, by one field's value, as the two stores do."""

    def held(name: str, value: str) -> list[str]:
        return [f"kay://entity/note/{i}" for i, row in enumerate(rows, start=1) if row.get(name) == value]

    return held


@pytest.mark.parametrize(
    ("write", "refused"),
    [
        pytest.param({"title": "Plan", "about": "project/7"}, True, id="every member matches"),
        pytest.param({"title": "Plan", "about": "project/8"}, False, id="one member differs"),
        pytest.param({"title": "Plan"}, False, id="a member is empty, the group is not checked"),
        pytest.param({"title": "Other", "about": "project/7", "url": "https://example.com/a"}, True, id="a single field still holds"),
        pytest.param({"title": "Other", "about": "project/7"}, False, id="no group matches"),
    ],
)
def test_a_compound_group_refuses_only_when_every_member_matches(write: dict[str, str], refused: bool) -> None:
    held = _held({"title": "Plan", "about": "project/7", "url": "https://example.com/a"})
    ref = entity_ref("note", "9")
    if refused:
        with pytest.raises(A2KayError) as exc:
            duplicate_value(_NOTE, write, held, ref)
        assert exc.value.code == "duplicate_value"
        assert exc.value.details["existing"] == "kay://entity/note/1"
    else:
        duplicate_value(_NOTE, write, held, ref)


def test_a_compound_group_names_its_members_in_the_refusal() -> None:
    held = _held({"title": "Plan", "about": "project/7"})
    with pytest.raises(A2KayError) as exc:
        duplicate_value(_NOTE, {"title": "Plan", "about": "project/7"}, held, entity_ref("note", "9"))
    assert exc.value.details["field"] == "title + about"
    assert "title + about" in str(exc.value)


def _definition(unique: list[object]) -> dict[str, object]:
    return {
        "name": "s",
        "file_pattern": "S/{slug}.md",
        "id": {"type": "slug"},
        "shape": "leaf",
        "when_to_use": "x",
        "fields": [{"name": "title"}, {"name": "about"}],
        "unique": unique,
    }


def test_meta_schema_takes_a_compound_group_of_declared_fields() -> None:
    assert validate_type_definition(_definition(["title", ["title", "about"]])) == []


@pytest.mark.parametrize(
    ("unique", "named"),
    [
        pytest.param([["title", "url"]], "url", id="a member the kind lacks"),
        pytest.param([["title"]], "title", id="a group of one is a plain field"),
    ],
)
def test_meta_schema_refuses_a_bad_compound_group(unique: list[object], named: str) -> None:
    assert any(named in r for r in validate_type_definition(_definition(unique)))
