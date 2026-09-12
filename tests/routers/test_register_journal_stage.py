"""Tests for the register/register_item, journal, and stage kernel kinds
(register-kind spec, journal-kind spec, stage-kind spec)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.core.typed_errors import ValidationError
from a2kay.routers.entity import EntityRouter
from a2kay.routers.graph import GraphRouter
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService

if TYPE_CHECKING:
    from pathlib import Path


def _setup(tmp_path: Path) -> tuple[EntityRouter, GraphRouter, VaultLayout]:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    install_bootstrap(layout, pack="k")
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    validation = ValidationService(schemas=ontology.schemas, ref_resolver=graph)
    entity = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    graph_router = GraphRouter(graph=graph, validation=validation, vault=layout.vault_root)
    return entity, graph_router, layout


def _run(coro):
    return asyncio.run(coro)


def _make_project(entity: EntityRouter, id_: str = "136", slug: str = "a2kay") -> None:
    _run(entity.create(type_="project", id_=id_, slug=slug, frontmatter={"title": "a2kay"}))


# --- register + register_item (register-kind) --------------------------------


def test_register_created_under_a_project(tmp_path: Path) -> None:
    entity, _, layout = _setup(tmp_path)
    _make_project(entity)
    _run(entity.create(type_="register", parent="136", slug="risks", frontmatter={"title": "Risks"}))
    assert (layout.vault_root / "Projects" / "136-a2kay" / "registers" / "risks" / "README.md").exists()


def test_register_item_nested_with_stable_ordinals_never_reused(tmp_path: Path) -> None:
    entity, _, layout = _setup(tmp_path)
    _make_project(entity)
    _run(entity.create(type_="register", parent="136", slug="risks", frontmatter={"title": "Risks"}))
    first = _run(entity.create(type_="register_item", parent="register/risks", slug="scope-creep", frontmatter={"title": "Scope creep"}))
    assert (layout.vault_root / "Projects" / "136-a2kay" / "registers" / "risks" / f"{first.id}-scope-creep.md").exists()
    second = _run(
        entity.create(type_="register_item", parent="register/risks", slug="vendor-lockin", frontmatter={"title": "Vendor lock-in"})
    )
    assert int(second.id) == int(first.id) + 1

    # Deleting the first item never frees its ordinal for reuse (never-reused ids).
    # `delete`/`read` resolve by the graph's CANONICAL numeric id (ADR 0032), which is
    # padding-insensitive — the zero-padded `.id` from `create` must be unpadded here.
    _run(entity.delete(type_="register_item", id_=str(int(first.id))))
    third = _run(
        entity.create(type_="register_item", parent="register/risks", slug="budget-overrun", frontmatter={"title": "Budget overrun"})
    )
    assert int(third.id) > int(second.id)


def test_register_item_out_of_vocab_status_validates_clean(tmp_path: Path) -> None:
    """register-kind: status vocabularies are conventions, not engine-enforced enums."""
    entity, _, _ = _setup(tmp_path)
    _make_project(entity)
    _run(
        entity.create(
            type_="register",
            parent="136",
            slug="hypotheses",
            frontmatter={"title": "Hypotheses", "item_kind": "hypothesis", "status_vocab": ["open", "validated", "killed"]},
        )
    )
    # "parked" is not in status_vocab — create must still succeed, no enum block.
    out = _run(
        entity.create(
            type_="register_item",
            parent="register/hypotheses",
            slug="ai-adoption",
            frontmatter={"title": "AI adoption", "status": "parked"},
        )
    )
    read = _run(entity.read(type_="register_item", id_=str(int(out.id))))
    assert read.frontmatter["status"] == "parked"


def test_hypotheses_queried_across_the_vault_via_item_kind(tmp_path: Path) -> None:
    entity, graph, _ = _setup(tmp_path)
    _make_project(entity, id_="136", slug="a2kay")
    _make_project(entity, id_="137", slug="other")
    _run(entity.create(type_="register", parent="136", slug="hyp-a", frontmatter={"title": "Hyp A", "item_kind": "hypothesis"}))
    _run(entity.create(type_="register", parent="137", slug="hyp-b", frontmatter={"title": "Hyp B", "item_kind": "hypothesis"}))
    _run(entity.create(type_="register", parent="136", slug="not-hyp", frontmatter={"title": "Leads", "item_kind": "lead"}))
    page = _run(graph.query(type_="register", where={"item_kind": "hypothesis"}))
    assert {i.id for i in page.items} == {"hyp-a", "hyp-b"}


# --- journal (journal-kind) ----------------------------------------------------


def test_journal_entry_created_for_a_date(tmp_path: Path) -> None:
    entity, _, layout = _setup(tmp_path)
    _make_project(entity)
    _run(entity.create(type_="journal", parent="136", id_="2026-07-14"))
    assert (layout.vault_root / "Projects" / "136-a2kay" / "journal" / "2026" / "07" / "2026-07-14.md").exists()


def test_journal_duplicate_date_rejected(tmp_path: Path) -> None:
    entity, _, _ = _setup(tmp_path)
    _make_project(entity)
    _run(entity.create(type_="journal", parent="136", id_="2026-07-14"))
    with pytest.raises(ValidationError) as exc:
        _run(entity.create(type_="journal", parent="136", id_="2026-07-14"))
    assert exc.value.details["reason"] == "id_exists"


# --- stage (stage-kind) ---------------------------------------------------------


def test_stage_created_under_a_project(tmp_path: Path) -> None:
    entity, _, layout = _setup(tmp_path)
    _run(entity.create(type_="project", id_="134", slug="Globex Analytics-presale", frontmatter={"title": "Globex Analytics presale"}))
    _run(entity.create(type_="stage", parent="134", slug="02-poc-pitch", frontmatter={"title": "PoC pitch"}))
    assert (layout.vault_root / "Projects" / "134-Globex Analytics-presale" / "stages" / "02-poc-pitch" / "README.md").exists()


def test_stage_created_under_a_research(tmp_path: Path) -> None:
    entity, _, layout = _setup(tmp_path)
    _run(entity.create(type_="research", id_="270", slug="a2kit-structural-audit", frontmatter={"title": "a2kit audit"}))
    _run(entity.create(type_="stage", parent="270", slug="01-round-1", frontmatter={"title": "Round 1"}))
    assert (layout.vault_root / "Researches" / "270-a2kit-structural-audit" / "stages" / "01-round-1" / "README.md").exists()


def test_decision_nests_inside_a_stage(tmp_path: Path) -> None:
    entity, _, layout = _setup(tmp_path)
    _run(entity.create(type_="project", id_="134", slug="Globex Analytics-presale", frontmatter={"title": "Globex Analytics presale"}))
    _run(entity.create(type_="stage", parent="134", slug="02-poc-pitch", frontmatter={"title": "PoC pitch"}))
    out = _run(entity.create(type_="decision", parent="stage/02-poc-pitch", slug="scope", frontmatter={"title": "Scope"}))
    assert (
        layout.vault_root / "Projects" / "134-Globex Analytics-presale" / "stages" / "02-poc-pitch" / "decisions" / f"{out.id}-scope.md"
    ).exists()


def test_stage_in_stage_rejected(tmp_path: Path) -> None:
    entity, _, _ = _setup(tmp_path)
    _run(entity.create(type_="project", id_="134", slug="Globex Analytics-presale", frontmatter={"title": "Globex Analytics presale"}))
    _run(entity.create(type_="stage", parent="134", slug="02-poc-pitch", frontmatter={"title": "PoC pitch"}))
    with pytest.raises(ValidationError) as exc:
        _run(entity.create(type_="stage", parent="stage/02-poc-pitch", slug="nested", frontmatter={"title": "Nested"}))
    assert exc.value.details["reason"] == "child_type_not_permitted"
