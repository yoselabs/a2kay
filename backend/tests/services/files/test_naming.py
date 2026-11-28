"""A file's name renders from the entity, not from a caller's slug (entity-is-fields-and-meta D7)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import A2KayError, IdRequiredError, ValidationFailedError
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
    created = store.create("project", fields={"title": "Acme Rollout"}, body="Notes.\n").entity
    assert store.locate(created.ref) == f"Projects/{int(created.id):03}-acme-rollout/README.md"


def test_a_numbered_kind_with_no_title_is_refused(tmp_path: Path) -> None:
    """`title` is required, so a create without one never reaches the name (required-means-content)."""
    store = _store(tmp_path)
    with pytest.raises(ValidationFailedError, match="required_field"):
        store.create("project", id_="7", body="Notes.\n")


def test_a_retitle_does_not_rename(tmp_path: Path) -> None:
    store = _store(tmp_path)
    ref = store.create("project", id_="7", fields={"title": "Acme"}, body="Notes.\n").entity.ref
    store.save(ref, fields={"title": "Fabrikam"})
    assert store.locate(ref) == "Projects/007-acme/README.md"


def test_a_position_kind_is_named_by_its_title(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.create("project", id_="7", fields={"title": "Acme"}, body="Notes.\n")
    decision = store.create(
        "decision",
        parent=entity_ref("project", "7"),
        fields={"title": "Use DuckDB", "decided_by": "person/ada-quill", "source_lost": "fixture"},
        body="Notes.\n",
    ).entity
    assert store.locate(decision.ref) == "Projects/007-acme/decisions/0001-use-duckdb.md"


def test_a_slug_named_create_with_nothing_to_name_it_by_is_refused(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.create("project", id_="7", fields={"title": "Acme"}, body="Notes.\n")
    with pytest.raises(IdRequiredError, match="id_required"):
        store.create("doc", parent=entity_ref("project", "7"), fields={"status": "draft"})


# --- a kind placed at the root or under a parent (ontology-v2 D9) -------------


def test_a_journal_without_a_parent_lands_at_the_root(tmp_path: Path) -> None:
    store = _store(tmp_path)
    journal = store.create("journal", id_="2026-10-02", body="Notes.\n").entity
    assert store.locate(journal.ref) == "Journals/2026/10/2026-10-02.md"
    assert journal.parent is None


def test_a_journal_with_a_parent_lands_under_it(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.create("project", id_="7", fields={"title": "Acme"}, body="Notes.\n")
    journal = store.create("journal", id_="2026-10-02", parent=entity_ref("project", "7"), body="Notes.\n").entity
    assert store.locate(journal.ref) == "Projects/007-acme/journal/2026/10/2026-10-02.md"
    assert journal.parent == entity_ref("project", "7")


def test_a_nested_only_kind_still_needs_a_parent(tmp_path: Path) -> None:
    store = _store(tmp_path)
    with pytest.raises(A2KayError) as exc:
        store.create("decision", fields={"title": "Use DuckDB"}, body="Notes.\n")
    assert exc.value.code == "invalid_argument"


# --- a slug id is cut at a word, and a live collision names its parent (a2kay-6g7p.2) ---------

_LONG = "The only published quality metric attached to a contract test is the pass rate"


def test_a_long_title_gives_an_id_that_ends_at_a_whole_word(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.create("project", id_="7", fields={"title": "Acme"}, body="Notes.\n")
    made = store.create("doc", parent=entity_ref("project", "7"), fields={"title": _LONG}).entity
    assert made.id == "the-only-published-quality-metric-attached-to-a"
    assert len(made.id) <= 48


def test_a_live_collision_takes_the_next_number_whatever_the_parent(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.create("project", id_="7", fields={"title": "Acme"}, body="Notes.\n")
    store.create("project", id_="8", fields={"title": "Zephyr"}, body="Notes.\n")
    first = store.create("doc", parent=entity_ref("project", "7"), fields={"title": "Risks"}).entity
    second = store.create("doc", parent=entity_ref("project", "8"), fields={"title": "Risks"}).entity
    third = store.create("doc", parent=entity_ref("project", "8"), fields={"title": "Risks"}).entity
    assert (first.id, second.id, third.id) == ("risks", "risks-2", "risks-3")


def test_a_numbered_slug_stays_within_the_length_limit(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.create("project", id_="7", fields={"title": "Acme"}, body="Notes.\n")
    store.create("doc", parent=entity_ref("project", "7"), fields={"title": _LONG})
    again = store.create("doc", parent=entity_ref("project", "7"), fields={"title": _LONG}).entity
    assert again.id == "the-only-published-quality-metric-attached-to-a-2"
    assert len(again.id) <= 52
