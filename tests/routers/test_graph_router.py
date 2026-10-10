"""Tests for GraphRouter — read-only graph queries (graph-index spec)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.routers.entity import EntityRouter
from a2kay.routers.graph import GraphRouter
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path


def _setup(tmp_path: Path) -> tuple[EntityRouter, GraphRouter]:
    v = build_vault(tmp_path)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    validation = ValidationService(schemas=ontology, ref_resolver=graph)
    entity = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    graph_router = GraphRouter(graph=graph, validation=validation, vault=layout.vault_root)
    return entity, graph_router


def test_backlinks_filter_by_origin(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    run(entity.create(type_="project", id_="136", title="a2kay"))
    run(entity.create(type_="decision", id_="0001", parent="project/136", title="One"))
    contained = run(graph.backlinks(type_="project", id_="136", origin="contained_in"))
    assert all(e["origin"] == "contained_in" for e in contained)
    assert any("decision" in e["source_uri"] or "timeline" in e["source_uri"] for e in contained)


def test_broken_refs_carry_fuzzy_suggestions(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    entity = EntityRouter(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance="kay-test")
    graph = GraphRouter(graph=v.graph, validation=validation, vault=v.layout.vault_root)
    run(entity.create(type_="note", title="Globex"))
    # a2kay refuses a write that adds a broken link; a file edited outside it is where one comes from.
    run(entity.create(type_="note", title="Other"))
    (other,) = (p for p in v.root.rglob("*.md") if "title: Other" in p.read_text(encoding="utf-8"))
    other.write_text(other.read_text(encoding="utf-8") + "see [[Globx]] typo\n", encoding="utf-8")
    v.reindex()
    broken = run(graph.broken_refs())
    typo = next((b for b in broken if b["link_text"] == "Globx"), None)
    assert typo is not None
    assert any("globex" in s["uri"] for s in typo["suggested_targets"])


# --- query (lean-mcp-surface D-1): folds list_/contains/backlinks/outgoing ---


# --- transitive containment end-to-end (graph-index D-D) ---------------------


def _seed_register_tree(entity: EntityRouter) -> None:
    """project → register → register_item: an item two levels below the project."""
    run(entity.create(type_="project", id_="134", title="Acme presale"))
    run(entity.create(type_="decision", parent="project/134", title="Scope"))
    run(entity.create(type_="register", parent="project/134", title="Risks"))
    run(entity.create(type_="register_item", parent="register/risks", title="Scope creep"))


# --- a fact past its expiry date (ontology-v2: a claim's `expires`) -----------


def _setup_with_expiring_notes(tmp_path: Path) -> tuple[EntityRouter, GraphRouter]:
    v = build_vault(tmp_path)
    path = v.layout.ontology_dir / "note.yml"
    path.write_text(path.read_text(encoding="utf-8").rstrip("\n") + "\n  - name: expires\n    type: datetime\n", encoding="utf-8")
    v.ontology.load()
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    entity = EntityRouter(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance="kay-test")
    return entity, GraphRouter(graph=v.graph, validation=validation, vault=v.layout.vault_root)


def test_an_entity_past_its_expires_date_is_reported(tmp_path: Path) -> None:
    entity, graph = _setup_with_expiring_notes(tmp_path)
    run(entity.create(type_="note", title="Old market fact", fields={"expires": "2020-01-01"}))
    run(entity.create(type_="note", title="Fresh fact", fields={"expires": "2999-01-01"}))
    report = run(graph.validate_vault())
    expired = [row for row in report.schema_findings if row.check == "expired"]
    assert len(expired) == 1
    assert "old-market-fact" in expired[0].reason
    assert "2020-01-01" in expired[0].reason
    assert expired[0].severity == "warn"
