"""A file's name renders from the entity, not from a caller's slug (entity-is-fields-and-meta D7)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import ValidationError
from a2kay.core.uri import ref as entity_ref
from a2kay.services.files.store import VaultEntityStore
from a2kay.services.validation import ValidationService
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path


def _store(tmp_path: Path) -> VaultEntityStore:
    v = build_vault(tmp_path)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    return VaultEntityStore(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance=v.instance)


def test_a_numbered_kind_is_named_by_its_title(tmp_path: Path) -> None:
    store = _store(tmp_path)
    created = store.create("project", fields={"title": "Acme Rollout"}).entity
    assert store.locate(created.ref) == f"Projects/{int(created.id):03}-acme-rollout/README.md"


def test_a_numbered_kind_with_no_title_is_refused(tmp_path: Path) -> None:
    """`title` is required, so a create without one never reaches the name (required-means-content)."""
    store = _store(tmp_path)
    with pytest.raises(ValidationError, match="required_field"):
        store.create("project", id_="7")


def test_a_retitle_does_not_rename(tmp_path: Path) -> None:
    store = _store(tmp_path)
    ref = store.create("project", id_="7", fields={"title": "Acme"}).entity.ref
    store.save(ref, set={"title": "Fabrikam"})
    assert store.locate(ref) == "Projects/007-acme/README.md"


def test_a_position_kind_is_named_by_its_title(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.create("project", id_="7", fields={"title": "Acme"})
    decision = store.create("decision", parent=entity_ref("project", "7"), fields={"title": "Use DuckDB"}).entity
    assert store.locate(decision.ref) == "Projects/007-acme/decisions/0001-use-duckdb.md"


def test_a_slug_named_kind_is_named_by_its_id(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.create("project", id_="7", fields={"title": "Acme"})
    artifact = store.create("artifact", id_="deck", parent=entity_ref("project", "7"), fields={"title": "Pitch deck"}).entity
    assert store.locate(artifact.ref) == "Projects/007-acme/artifacts/deck.md"


def test_a_slug_named_create_with_only_a_title_takes_its_id_from_it(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.create("project", id_="7", fields={"title": "Acme"})
    artifact = store.create("artifact", parent=entity_ref("project", "7"), fields={"title": "Pitch Deck"}).entity
    assert artifact.id == "pitch-deck"


def test_a_slug_named_create_with_nothing_to_name_it_by_is_refused(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.create("project", id_="7", fields={"title": "Acme"})
    with pytest.raises(ValidationError, match="id_required"):
        store.create("artifact", parent=entity_ref("project", "7"), fields={"status": "draft"})


# --- a kind placed at the root or under a parent (ontology-v2 D9) -------------


def _store_with_root_journal(tmp_path: Path) -> VaultEntityStore:
    v = build_vault(tmp_path)
    path = v.layout.ontology_dir / "journal.yml"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("file_pattern:", 'root_pattern: "Journals/{yyyy}/{mm}/{slug}.md"\nfile_pattern:', 1), encoding="utf-8")
    v.ontology.load()
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    return VaultEntityStore(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance=v.instance)


def test_a_journal_without_a_parent_lands_at_the_root(tmp_path: Path) -> None:
    store = _store_with_root_journal(tmp_path)
    journal = store.create("journal", id_="2026-10-02").entity
    assert store.locate(journal.ref) == "Journals/2026/10/2026-10-02.md"
    assert journal.parent is None


def test_a_journal_with_a_parent_lands_under_it(tmp_path: Path) -> None:
    store = _store_with_root_journal(tmp_path)
    store.create("project", id_="7", fields={"title": "Acme"})
    journal = store.create("journal", id_="2026-10-02", parent=entity_ref("project", "7")).entity
    assert store.locate(journal.ref) == "Projects/007-acme/journal/2026/10/2026-10-02.md"
    assert journal.parent == entity_ref("project", "7")


def test_a_nested_only_kind_still_needs_a_parent(tmp_path: Path) -> None:
    store = _store(tmp_path)
    with pytest.raises(ValidationError) as exc:
        store.create("decision", fields={"title": "Use DuckDB"})
    assert exc.value.details["reason"] == "parent_required"
