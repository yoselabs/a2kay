"""Tests for GraphRouter — read-only graph queries (graph-index spec)."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.core.typed_errors import ValidationError
from a2kay.routers.entity import EntityRouter
from a2kay.routers.graph import GraphRouter
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService


def _setup(tmp_path: Path) -> tuple[EntityRouter, GraphRouter]:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    install_bootstrap(layout)
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    validation = ValidationService(schemas=ontology.schemas, ref_resolver=graph)
    entity = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    graph_router = GraphRouter(graph=graph, validation=validation, vault=layout.vault_root)
    return entity, graph_router


def _run(coro):
    return asyncio.run(coro)


def test_contains_lists_nested_adrs(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    _run(entity.create(entity_type="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    _run(entity.create(entity_type="adr", id="0001", slug="one", parent="136", frontmatter={"title": "One", "parent": "136"}))
    _run(entity.create(entity_type="adr", id="0002", slug="two", parent="136", frontmatter={"title": "Two", "parent": "136"}))
    children = _run(graph.contains(entity_type="project", id="136"))
    adr_ids = {c["id"] for c in children if c["type"] == "adr"}
    # ADR ids are numeric → canonicalized padding-insensitive (ADR 0032): the
    # files stay 0001-one.md / 0002-two.md, but identity is the unpadded 1 / 2.
    assert {"1", "2"} <= adr_ids


def test_backlinks_filter_by_origin(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    _run(entity.create(entity_type="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    _run(entity.create(entity_type="adr", id="0001", slug="one", parent="136", frontmatter={"title": "One", "parent": "136"}))
    contained = _run(graph.backlinks(entity_type="project", id="136", origin="contained_in"))
    assert all(e["origin"] == "contained_in" for e in contained)
    assert any("adr" in e["source_uri"] or "timeline" in e["source_uri"] for e in contained)


def test_broken_refs_carry_fuzzy_suggestions(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    _run(entity.create(entity_type="note", slug="globex", frontmatter={"title": "Globex"}))
    _run(entity.create(entity_type="note", slug="other", body="see [[Globx]] typo\n"))
    broken = _run(graph.broken_refs())
    typo = next((b for b in broken if b["link_text"] == "Globx"), None)
    assert typo is not None
    assert any("globex" in s["uri"] for s in typo["suggested_targets"])


def test_walk_returns_neighbors(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    _run(entity.create(entity_type="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    _run(entity.create(entity_type="adr", id="0001", slug="one", parent="136", frontmatter={"title": "One", "parent": "136"}))
    result = _run(graph.walk(entity_type="project", id="136"))
    assert "kay://entity/project/136" in result.nodes
    assert len(result.nodes) >= 2  # at least the timeline + adr neighbors


def test_proposed_edges_empty(tmp_path: Path) -> None:
    _, graph = _setup(tmp_path)
    assert _run(graph.proposed_edges()) == []


# --- query (lean-mcp-surface D-1): folds list_/contains/backlinks/outgoing ---


def test_query_by_kind_folds_list(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    for i in range(3):
        _run(entity.create(entity_type="project", id=str(200 + i), slug=f"p{i}", frontmatter={"title": f"P{i}"}))
    page = _run(graph.query(entity_type="project"))
    ids = {it.id for it in page.items}
    assert {"200", "201", "202"} <= ids
    assert all(it.type == "project" for it in page.items)


def test_query_by_parent_folds_contains(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    _run(entity.create(entity_type="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    _run(entity.create(entity_type="adr", id="0001", slug="one", parent="136", frontmatter={"title": "One", "parent": "136"}))
    _run(entity.create(entity_type="adr", id="0002", slug="two", parent="136", frontmatter={"title": "Two", "parent": "136"}))
    page = _run(graph.query(parent="project/136"))
    adr_ids = {it.id for it in page.items if it.type == "adr"}
    assert {"1", "2"} <= adr_ids


def test_query_by_backlinks_of_folds_backlinks(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    _run(entity.create(entity_type="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    _run(entity.create(entity_type="adr", id="0001", slug="one", parent="136", frontmatter={"title": "One", "parent": "136"}))
    page = _run(graph.query(backlinks_of="project/136"))
    assert any("adr" in it.uri or "timeline" in it.uri for it in page.items)


def test_query_by_outgoing_of_folds_outgoing(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    _run(entity.create(entity_type="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    _run(entity.create(entity_type="adr", id="0001", slug="one", parent="136", frontmatter={"title": "One", "parent": "136"}))
    page = _run(graph.query(outgoing_of="adr/1"))
    # adr/1's contained_in edge targets the project.
    assert any(it.uri == "kay://entity/project/136" for it in page.items)


def test_query_where_filters_by_title(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    _run(entity.create(entity_type="project", id="300", slug="alpha", frontmatter={"title": "Alpha"}))
    _run(entity.create(entity_type="project", id="301", slug="beta", frontmatter={"title": "Beta"}))
    page = _run(graph.query(entity_type="project", where={"title": "Alpha"}))
    assert {it.id for it in page.items} == {"300"}


def test_query_unknown_where_field_rejected(tmp_path: Path) -> None:
    _, graph = _setup(tmp_path)
    with pytest.raises(ValidationError) as exc:
        _run(graph.query(where={"secret": "x"}))
    assert exc.value.details["reason"] == "unknown_filter_field"


def test_query_paginates(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    for i in range(5):
        _run(entity.create(entity_type="project", id=str(400 + i), slug=f"p{i}", frontmatter={"title": f"P{i}"}))
    page1 = _run(graph.query(entity_type="project", limit=2))
    assert len(page1.items) == 2
    assert page1.next_cursor is not None
    page2 = _run(graph.query(entity_type="project", limit=2, cursor=page1.next_cursor))
    assert len(page2.items) == 2
