"""A kind may declare fields no two of its entities share (ontology-v2: one source per URL).

Both stores answer the same way (AGENTS.md §2: two backends, one surface).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.meta_schema import validate_type_definition
from a2kay.core.typed_errors import ValidationError
from a2kay.services.entity_store_memory import MemoryEntityStore
from a2kay.services.files.store import VaultEntityStore
from a2kay.services.validation import ValidationService
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.services.entity_store import EntityStore

_URL = "https://example.com/report"


@pytest.fixture(params=["vault", "memory"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> EntityStore:
    v = build_vault(tmp_path)
    path = v.layout.ontology_dir / "source.yml"
    path.write_text(path.read_text(encoding="utf-8").replace("shape: leaf", "shape: leaf\nunique: [url]", 1), encoding="utf-8")
    v.ontology.load()
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    if request.param == "vault":
        return VaultEntityStore(
            vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance=v.instance
        )
    return MemoryEntityStore(ontology=v.ontology, validation=validation)


def test_a_second_source_with_the_same_url_is_refused(store: EntityStore) -> None:
    first = store.create("source", fields={"title": "Report", "url": _URL}).entity
    with pytest.raises(ValidationError) as exc:
        store.create("source", fields={"title": "Report again", "url": _URL})
    assert exc.value.details["reason"] == "duplicate_value"
    assert exc.value.details["existing"] == str(first.ref)


def test_moving_a_source_onto_another_url_is_refused(store: EntityStore) -> None:
    store.create("source", fields={"title": "Report", "url": _URL})
    other = store.create("source", fields={"title": "Other", "url": "https://example.com/other"}).entity
    with pytest.raises(ValidationError) as exc:
        store.save(other.ref, set={"url": _URL})
    assert exc.value.details["reason"] == "duplicate_value"


def test_saving_a_source_keeps_its_own_url(store: EntityStore) -> None:
    source = store.create("source", fields={"title": "Report", "url": _URL}).entity
    assert store.save(source.ref, set={"note": "read twice"}).changed


def test_sources_without_a_url_do_not_collide(store: EntityStore) -> None:
    store.create("source", fields={"title": "A"})
    store.create("source", fields={"title": "B"})


def test_meta_schema_refuses_a_unique_field_the_kind_lacks() -> None:
    raw = {"name": "s", "file_pattern": "S/{slug}.md", "when_to_use": "x", "fields": [{"name": "title"}], "unique": ["url"]}
    assert any("url" in r for r in validate_type_definition(raw))
