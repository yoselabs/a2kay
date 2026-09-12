"""Tests for GraphRouter — read-only graph queries (graph-index spec)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.routers.entity import EntityRouter
from a2kay.routers.graph import GraphRouter
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService

if TYPE_CHECKING:
    from pathlib import Path


def _setup(tmp_path: Path) -> tuple[EntityRouter, GraphRouter]:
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
    return entity, graph_router


def _run(coro):
    return asyncio.run(coro)


def test_contains_lists_nested_adrs(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    _run(entity.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    _run(entity.create(type_="decision", id_="0001", slug="one", parent="136", frontmatter={"title": "One", "parent": "136"}))
    _run(entity.create(type_="decision", id_="0002", slug="two", parent="136", frontmatter={"title": "Two", "parent": "136"}))
    children = _run(graph.contains(type_="project", id_="136"))
    adr_ids = {c["id"] for c in children if c["type"] == "decision"}
    # ADR ids are numeric → canonicalized padding-insensitive (ADR 0032): the
    # files stay 0001-one.md / 0002-two.md, but identity is the unpadded 1 / 2.
    assert {"1", "2"} <= adr_ids


def test_backlinks_filter_by_origin(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    _run(entity.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    _run(entity.create(type_="decision", id_="0001", slug="one", parent="136", frontmatter={"title": "One", "parent": "136"}))
    contained = _run(graph.backlinks(type_="project", id_="136", origin="contained_in"))
    assert all(e["origin"] == "contained_in" for e in contained)
    assert any("decision" in e["source_uri"] or "timeline" in e["source_uri"] for e in contained)


def test_broken_refs_carry_fuzzy_suggestions(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    _run(entity.create(type_="note", slug="globex", frontmatter={"title": "Globex"}))
    _run(entity.create(type_="note", slug="other", body="see [[Globx]] typo\n"))
    broken = _run(graph.broken_refs())
    typo = next((b for b in broken if b["link_text"] == "Globx"), None)
    assert typo is not None
    assert any("globex" in s["uri"] for s in typo["suggested_targets"])


def test_walk_returns_neighbors(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    _run(entity.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    _run(entity.create(type_="decision", id_="0001", slug="one", parent="136", frontmatter={"title": "One", "parent": "136"}))
    result = _run(graph.walk(type_="project", id_="136"))
    assert "kay://entity/project/136" in result.nodes
    assert len(result.nodes) >= 2  # at least the timeline + decision neighbors


def test_proposed_edges_empty(tmp_path: Path) -> None:
    _, graph = _setup(tmp_path)
    assert _run(graph.proposed_edges()) == []


# --- query (lean-mcp-surface D-1): folds list_/contains/backlinks/outgoing ---


def test_query_by_kind_folds_list(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    for i in range(3):
        _run(entity.create(type_="project", id_=str(200 + i), slug=f"p{i}", frontmatter={"title": f"P{i}"}))
    page = _run(graph.query(type_="project"))
    ids = {it.id for it in page.items}
    assert {"200", "201", "202"} <= ids
    assert all(it.type == "project" for it in page.items)


def test_query_by_parent_folds_contains(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    _run(entity.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    _run(entity.create(type_="decision", id_="0001", slug="one", parent="136", frontmatter={"title": "One", "parent": "136"}))
    _run(entity.create(type_="decision", id_="0002", slug="two", parent="136", frontmatter={"title": "Two", "parent": "136"}))
    page = _run(graph.query(parent="project/136"))
    adr_ids = {it.id for it in page.items if it.type == "decision"}
    assert {"1", "2"} <= adr_ids


def test_query_by_backlinks_of_folds_backlinks(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    _run(entity.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    _run(entity.create(type_="decision", id_="0001", slug="one", parent="136", frontmatter={"title": "One", "parent": "136"}))
    page = _run(graph.query(backlinks_of="project/136"))
    assert any("decision" in it.uri or "timeline" in it.uri for it in page.items)


def test_query_by_outgoing_of_folds_outgoing(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    _run(entity.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    _run(entity.create(type_="decision", id_="0001", slug="one", parent="136", frontmatter={"title": "One", "parent": "136"}))
    page = _run(graph.query(outgoing_of="decision/1"))
    # decision/1's contained_in edge targets the project.
    assert any(it.uri == "kay://entity/project/136" for it in page.items)


def test_query_where_filters_by_title(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    _run(entity.create(type_="project", id_="300", slug="alpha", frontmatter={"title": "Alpha"}))
    _run(entity.create(type_="project", id_="301", slug="beta", frontmatter={"title": "Beta"}))
    page = _run(graph.query(type_="project", where={"title": "Alpha"}))
    assert {it.id for it in page.items} == {"300"}


def test_query_unknown_where_field_matches_nothing(tmp_path: Path) -> None:
    """generic-node-properties: an unknown key filters via node_prop and returns nothing
    when no node carries it, rather than raising."""
    _, graph = _setup(tmp_path)
    page = _run(graph.query(where={"secret": "x"}))
    assert page.items == []


def test_query_paginates(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    for i in range(5):
        _run(entity.create(type_="project", id_=str(400 + i), slug=f"p{i}", frontmatter={"title": f"P{i}"}))
    page1 = _run(graph.query(type_="project", limit=2))
    assert len(page1.items) == 2
    assert page1.next_cursor is not None
    page2 = _run(graph.query(type_="project", limit=2, cursor=page1.next_cursor))
    assert len(page2.items) == 2


# --- transitive containment end-to-end (graph-index D-D) ---------------------


def _seed_stage_register_tree(entity: EntityRouter) -> None:
    _run(entity.create(type_="project", id_="134", slug="Globex Analytics-presale", frontmatter={"title": "Globex Analytics presale"}))
    _run(entity.create(type_="stage", parent="134", slug="02-poc-pitch", frontmatter={"title": "PoC pitch"}))
    _run(entity.create(type_="decision", parent="stage/02-poc-pitch", slug="scope", frontmatter={"title": "Scope"}))
    _run(entity.create(type_="register", parent="stage/02-poc-pitch", slug="risks", frontmatter={"title": "Risks"}))
    _run(entity.create(type_="register_item", parent="register/risks", slug="scope-creep", frontmatter={"title": "Scope creep"}))


def test_contains_default_transitive_reaches_stage_and_its_children(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    _seed_stage_register_tree(entity)
    children = _run(graph.contains(type_="project", id_="134"))
    types_seen = {c["type"] for c in children}
    assert {"stage", "decision", "register", "register_item"} <= types_seen


def test_contains_one_level_mode_returns_only_the_stage(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    _seed_stage_register_tree(entity)
    children = _run(graph.contains(type_="project", id_="134", transitive=False))
    types_seen = {c["type"] for c in children}
    assert types_seen == {"stage", "timeline"}


def test_query_parent_default_transitive_reaches_nested_register_item(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    _seed_stage_register_tree(entity)
    page = _run(graph.query(parent="project/134", type_="register_item"))
    assert len(page.items) == 1
    assert page.items[0].title == "Scope creep"


def test_query_parent_one_level_opt_out_misses_nested_register_item(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    _seed_stage_register_tree(entity)
    page = _run(graph.query(parent="project/134", type_="register_item", transitive=False))
    assert page.items == []


def test_second_stage_under_same_project_is_not_blocked_by_transitive_rollup(tmp_path: Path) -> None:
    """Cardinality enforcement must stay direct-children-only: a stage is 0..n on
    project, so a second stage must succeed even though the first stage's nested
    decision/register/register_item are now transitively "contained in" the project."""
    entity, graph = _setup(tmp_path)
    _seed_stage_register_tree(entity)
    _run(entity.create(type_="stage", parent="134", slug="03-close", frontmatter={"title": "Close"}))
    children = _run(graph.contains(type_="project", id_="134", transitive=False))
    assert {c["id"] for c in children if c["type"] == "stage"} == {"02-poc-pitch", "03-close"}
