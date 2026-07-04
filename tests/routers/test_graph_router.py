"""Tests for GraphRouter — read-only graph queries (graph-index spec)."""

from __future__ import annotations

import asyncio
from pathlib import Path

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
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
    _run(entity.create(kind="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    _run(entity.create(kind="adr", id="0001", slug="one", parent="136", frontmatter={"title": "One", "parent": "136"}))
    _run(entity.create(kind="adr", id="0002", slug="two", parent="136", frontmatter={"title": "Two", "parent": "136"}))
    children = _run(graph.contains(kind="project", id="136"))
    adr_ids = {c["id"] for c in children if c["kind"] == "adr"}
    # ADR ids are numeric → canonicalized padding-insensitive (ADR 0032): the
    # files stay 0001-one.md / 0002-two.md, but identity is the unpadded 1 / 2.
    assert {"1", "2"} <= adr_ids


def test_backlinks_filter_by_origin(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    _run(entity.create(kind="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    _run(entity.create(kind="adr", id="0001", slug="one", parent="136", frontmatter={"title": "One", "parent": "136"}))
    contained = _run(graph.backlinks(kind="project", id="136", origin="contained_in"))
    assert all(e["origin"] == "contained_in" for e in contained)
    assert any("adr" in e["source_uri"] or "timeline" in e["source_uri"] for e in contained)


def test_broken_refs_carry_fuzzy_suggestions(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    _run(entity.create(kind="note", slug="globex", frontmatter={"title": "Globex"}))
    _run(entity.create(kind="note", slug="other", body="see [[Globx]] typo\n"))
    broken = _run(graph.broken_refs())
    typo = next((b for b in broken if b["link_text"] == "Globx"), None)
    assert typo is not None
    assert any("globex" in s["uri"] for s in typo["suggested_targets"])


def test_walk_returns_neighbors(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    _run(entity.create(kind="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    _run(entity.create(kind="adr", id="0001", slug="one", parent="136", frontmatter={"title": "One", "parent": "136"}))
    result = _run(graph.walk(kind="project", id="136"))
    assert "kay://entity/project/136" in result.nodes
    assert len(result.nodes) >= 2  # at least the timeline + adr neighbors


def test_proposed_edges_empty(tmp_path: Path) -> None:
    _, graph = _setup(tmp_path)
    assert _run(graph.proposed_edges()) == []
