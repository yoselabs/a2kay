"""Tests for the register/register_item, journal, and stage kernel kinds
(register-kind spec, journal-kind spec, stage-kind spec)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import ValidationError
from a2kay.routers.entity import EntityRouter
from a2kay.routers.graph import GraphRouter
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.layout import VaultLayout


def _setup(tmp_path: Path) -> tuple[EntityRouter, GraphRouter, VaultLayout]:
    v = build_vault(tmp_path)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    validation = ValidationService(schemas=ontology.schemas, ref_resolver=graph)
    entity = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    graph_router = GraphRouter(graph=graph, validation=validation, vault=layout.vault_root)
    return entity, graph_router, layout


def _make_project(entity: EntityRouter, id_: str = "136", slug: str = "a2kay") -> None:
    run(entity.create(type_="project", id_=id_, slug=slug, frontmatter={"title": "a2kay"}))


# --- register + register_item (register-kind) --------------------------------


def test_register_created_under_a_project(tmp_path: Path) -> None:
    entity, _, layout = _setup(tmp_path)
    _make_project(entity)
    run(entity.create(type_="register", parent="136", slug="risks", frontmatter={"title": "Risks"}))
    assert (layout.vault_root / "Projects" / "136-a2kay" / "registers" / "risks" / "README.md").exists()


def test_register_item_nested_with_stable_ordinals_never_reused(tmp_path: Path) -> None:
    entity, _, layout = _setup(tmp_path)
    _make_project(entity)
    run(entity.create(type_="register", parent="136", slug="risks", frontmatter={"title": "Risks"}))
    first = run(entity.create(type_="register_item", parent="register/risks", slug="scope-creep", frontmatter={"title": "Scope creep"}))
    # The FILENAME carries the pattern's zero-padding ({n:04}); the id does not.
    # Identity is canonical (ADR 0032), so `first.id` is "1" and the file is "0001-".
    assert (layout.vault_root / "Projects" / "136-a2kay" / "registers" / "risks" / "0001-scope-creep.md").exists()
    second = run(
        entity.create(type_="register_item", parent="register/risks", slug="vendor-lockin", frontmatter={"title": "Vendor lock-in"})
    )
    assert int(second.id) == int(first.id) + 1

    # Deleting the first item never frees its ordinal for reuse (never-reused ids).
    # `create` returns the CANONICAL id (ADR 0032), so it is handed straight back to
    # `delete` — this used to need an explicit unpad, because minting returned the
    # padded spelling and nothing else in the system agreed with it.
    run(entity.delete(type_="register_item", id_=first.id))
    third = run(
        entity.create(type_="register_item", parent="register/risks", slug="budget-overrun", frontmatter={"title": "Budget overrun"})
    )
    assert int(third.id) > int(second.id)


def test_register_item_out_of_vocab_status_validates_clean(tmp_path: Path) -> None:
    """register-kind: status vocabularies are conventions, not engine-enforced enums."""
    entity, _, _ = _setup(tmp_path)
    _make_project(entity)
    run(
        entity.create(
            type_="register",
            parent="136",
            slug="hypotheses",
            frontmatter={"title": "Hypotheses", "item_kind": "hypothesis", "status_vocab": ["open", "validated", "killed"]},
        )
    )
    # "parked" is not in status_vocab — create must still succeed, no enum block.
    out = run(
        entity.create(
            type_="register_item",
            parent="register/hypotheses",
            slug="ai-adoption",
            frontmatter={"title": "AI adoption", "status": "parked"},
        )
    )
    read = run(entity.read(type_="register_item", id_=out.id))
    assert read.frontmatter["status"] == "parked"


def test_hypotheses_queried_across_the_vault_via_item_kind(tmp_path: Path) -> None:
    entity, graph, _ = _setup(tmp_path)
    _make_project(entity, id_="136", slug="a2kay")
    _make_project(entity, id_="137", slug="other")
    run(entity.create(type_="register", parent="136", slug="hyp-a", frontmatter={"title": "Hyp A", "item_kind": "hypothesis"}))
    run(entity.create(type_="register", parent="137", slug="hyp-b", frontmatter={"title": "Hyp B", "item_kind": "hypothesis"}))
    run(entity.create(type_="register", parent="136", slug="not-hyp", frontmatter={"title": "Leads", "item_kind": "lead"}))
    page = run(graph.query(type_="register", where={"item_kind": "hypothesis"}))
    assert {i.id for i in page.items} == {"hyp-a", "hyp-b"}


# --- journal (journal-kind) ----------------------------------------------------


def test_journal_entry_created_for_a_date(tmp_path: Path) -> None:
    entity, _, layout = _setup(tmp_path)
    _make_project(entity)
    run(entity.create(type_="journal", parent="136", id_="2026-07-14"))
    assert (layout.vault_root / "Projects" / "136-a2kay" / "journal" / "2026" / "07" / "2026-07-14.md").exists()


def test_journal_duplicate_date_rejected(tmp_path: Path) -> None:
    entity, _, _ = _setup(tmp_path)
    _make_project(entity)
    run(entity.create(type_="journal", parent="136", id_="2026-07-14"))
    with pytest.raises(ValidationError) as exc:
        run(entity.create(type_="journal", parent="136", id_="2026-07-14"))
    assert exc.value.details["reason"] == "id_exists"


# --- stage (stage-kind) ---------------------------------------------------------


def test_stage_created_under_a_project(tmp_path: Path) -> None:
    entity, _, layout = _setup(tmp_path)
    run(entity.create(type_="project", id_="134", slug="Globex Analytics-presale", frontmatter={"title": "Globex Analytics presale"}))
    run(entity.create(type_="stage", parent="134", slug="02-poc-pitch", frontmatter={"title": "PoC pitch"}))
    assert (layout.vault_root / "Projects" / "134-Globex Analytics-presale" / "stages" / "02-poc-pitch" / "README.md").exists()


def test_stage_created_under_a_research(tmp_path: Path) -> None:
    entity, _, layout = _setup(tmp_path)
    run(entity.create(type_="research", id_="270", slug="a2kit-structural-audit", frontmatter={"title": "a2kit audit"}))
    run(entity.create(type_="stage", parent="270", slug="01-round-1", frontmatter={"title": "Round 1"}))
    assert (layout.vault_root / "Researches" / "270-a2kit-structural-audit" / "stages" / "01-round-1" / "README.md").exists()


def test_decision_nests_inside_a_stage(tmp_path: Path) -> None:
    entity, _, layout = _setup(tmp_path)
    run(entity.create(type_="project", id_="134", slug="Globex Analytics-presale", frontmatter={"title": "Globex Analytics presale"}))
    run(entity.create(type_="stage", parent="134", slug="02-poc-pitch", frontmatter={"title": "PoC pitch"}))
    out = run(entity.create(type_="decision", parent="stage/02-poc-pitch", slug="scope", frontmatter={"title": "Scope"}))
    # Padding is the file_pattern's ({n:04}), never the id's — see ADR 0032. The
    # returned path carries the padded filename; the returned id is canonical.
    rel = "Projects/134-Globex Analytics-presale/stages/02-poc-pitch/decisions/0001-scope.md"
    assert out.path == rel
    assert out.id == "1"
    assert (layout.vault_root / rel).exists()


def test_stage_in_stage_rejected(tmp_path: Path) -> None:
    entity, _, _ = _setup(tmp_path)
    run(entity.create(type_="project", id_="134", slug="Globex Analytics-presale", frontmatter={"title": "Globex Analytics presale"}))
    run(entity.create(type_="stage", parent="134", slug="02-poc-pitch", frontmatter={"title": "PoC pitch"}))
    with pytest.raises(ValidationError) as exc:
        run(entity.create(type_="stage", parent="stage/02-poc-pitch", slug="nested", frontmatter={"title": "Nested"}))
    assert exc.value.details["reason"] == "child_type_not_permitted"
