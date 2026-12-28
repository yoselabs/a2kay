"""Tests for the list/list_item and journal kernel kinds
(register-kind spec, journal-kind spec)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.routers.graph import GraphRouter
from a2kay.services.validation import ValidationService
from tests._helpers import decider, run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout
    from a2kay.routers.entity import EntityRouter


def _setup(tmp_path: Path) -> tuple[EntityRouter, GraphRouter, VaultLayout]:
    v = build_vault(tmp_path)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    validation = ValidationService(schemas=ontology, ref_resolver=graph)
    entity = v.entity_router()
    graph_router = GraphRouter(graph=graph, validation=validation, vault=layout.vault_root)
    return entity, graph_router, layout


def _make_project(entity: EntityRouter, id_: str = "136", title: str = "a2kay") -> None:
    run(entity.create(type_="project", id_=id_, title=title, body="Notes.\n"))


def _id(ref: str) -> int:
    return int(ref.rpartition("/")[2])


# --- list + list_item (register-kind) --------------------------------


def test_list_created_under_a_project(tmp_path: Path) -> None:
    entity, _, layout = _setup(tmp_path)
    _make_project(entity)
    run(entity.create(type_="list", parent="136", title="Risks", body="Notes.\n"))
    assert (layout.vault_root / "Projects" / "136-a2kay" / "lists" / "risks" / "README.md").exists()


def test_list_item_nested_with_stable_ordinals_never_reused(tmp_path: Path) -> None:
    entity, _, layout = _setup(tmp_path)
    _make_project(entity)
    run(entity.create(type_="list", parent="136", title="Risks", body="Notes.\n"))
    first = run(entity.create(type_="list_item", parent="list/risks", title="Scope creep", body="Notes.\n"))
    # The FILENAME carries the pattern's zero-padding ({n:04}); the id does not.
    # Identity is canonical (ADR 0032), so `first.ref` is "list_item/1" and the file is "0001-".
    assert (layout.vault_root / "Projects" / "136-a2kay" / "lists" / "risks" / "0001-scope-creep.md").exists()
    second = run(entity.create(type_="list_item", parent="list/risks", title="Vendor lock-in", body="Notes.\n"))
    assert _id(second.ref) == _id(first.ref) + 1

    # Deleting the first item never frees its ordinal for reuse (never-reused ids).
    # `create` returns the CANONICAL ref (ADR 0032), so it is handed straight back to
    # `delete` — this used to need an explicit unpad, because minting returned the
    # padded spelling and nothing else in the system agreed with it.
    run(entity.delete(ref=first.ref))
    third = run(entity.create(type_="list_item", parent="list/risks", title="Budget overrun", body="Notes.\n"))
    assert _id(third.ref) > _id(second.ref)


def test_list_item_out_of_vocab_status_validates_clean(tmp_path: Path) -> None:
    """register-kind: status vocabularies are conventions, not engine-enforced enums."""
    entity, _, _ = _setup(tmp_path)
    _make_project(entity)
    run(
        entity.create(
            type_="list",
            parent="136",
            title="Hypotheses",
            fields={"item_kind": "hypothesis", "status_vocab": ["open", "validated", "killed"]},
            body="Notes.\n",
        )
    )
    # "parked" is not in status_vocab — create must still succeed, no enum block.
    out = run(
        entity.create(
            type_="list_item",
            parent="list/hypotheses",
            title="AI adoption",
            fields={"status": "parked"},
            body="Notes.\n",
        )
    )
    read = run(entity.read(ref=out.ref))
    assert read.fields["status"] == "parked"


def test_hypotheses_queried_across_the_vault_via_item_kind(tmp_path: Path) -> None:
    entity, graph, _ = _setup(tmp_path)
    _make_project(entity, id_="136", title="a2kay")
    _make_project(entity, id_="137", title="other")
    run(entity.create(type_="list", parent="136", title="Hyp A", fields={"item_kind": "hypothesis"}, body="Notes.\n"))
    run(entity.create(type_="list", parent="137", title="Hyp B", fields={"item_kind": "hypothesis"}, body="Notes.\n"))
    run(entity.create(type_="list", parent="136", title="Leads", fields={"item_kind": "lead"}, body="Notes.\n"))
    page = run(graph.query(type_="list", where={"item_kind": "hypothesis"}))
    assert {i.id for i in page.items} == {"hyp-a", "hyp-b"}


# --- journal (journal-kind) ----------------------------------------------------


def test_journal_entry_created_for_a_date(tmp_path: Path) -> None:
    entity, _, layout = _setup(tmp_path)
    _make_project(entity)
    run(entity.create(type_="journal", parent="136", id_="2026-07-14", title="2026-07-14", body="Notes.\n"))
    assert (layout.vault_root / "Projects" / "136-a2kay" / "journal" / "2026" / "07" / "2026-07-14.md").exists()


# --- a numbered child under a project ---------------------------------------------


def test_a_decisions_filename_is_padded_and_its_id_is_not(tmp_path: Path) -> None:
    entity, _, layout = _setup(tmp_path)
    run(entity.create(type_="project", id_="134", title="Contoso presale", body="Notes.\n"))
    out = run(entity.create(type_="decision", fields=decider(entity), parent="134", title="Scope", body="Notes.\n"))
    # Padding is the file_pattern's ({n:04}), never the id's — see ADR 0032. The
    # file carries the padded filename; the returned ref is canonical.
    assert out.ref == "decision/1"
    assert (layout.vault_root / "Projects/134-contoso-presale/decisions/0001-scope.md").exists()
