"""Tests for GraphRouter — read-only graph queries (graph-index spec)."""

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


def _setup(tmp_path: Path) -> tuple[EntityRouter, GraphRouter]:
    v = build_vault(tmp_path)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    validation = ValidationService(schemas=ontology, ref_resolver=graph)
    entity = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    graph_router = GraphRouter(graph=graph, validation=validation, vault=layout.vault_root)
    return entity, graph_router


def test_contains_lists_nested_adrs(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    run(entity.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    run(entity.create(type_="decision", id_="0001", slug="one", parent="136", frontmatter={"title": "One", "parent": "136"}))
    run(entity.create(type_="decision", id_="0002", slug="two", parent="136", frontmatter={"title": "Two", "parent": "136"}))
    children = run(graph.contains(type_="project", id_="136"))
    adr_ids = {c["id"] for c in children if c["type"] == "decision"}
    # ADR ids are numeric → canonicalized padding-insensitive (ADR 0032): the
    # files stay 0001-one.md / 0002-two.md, but identity is the unpadded 1 / 2.
    assert {"1", "2"} <= adr_ids


def test_backlinks_filter_by_origin(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    run(entity.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    run(entity.create(type_="decision", id_="0001", slug="one", parent="136", frontmatter={"title": "One", "parent": "136"}))
    contained = run(graph.backlinks(type_="project", id_="136", origin="contained_in"))
    assert all(e["origin"] == "contained_in" for e in contained)
    assert any("decision" in e["source_uri"] or "timeline" in e["source_uri"] for e in contained)


def test_broken_refs_carry_fuzzy_suggestions(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    run(entity.create(type_="note", slug="globex", frontmatter={"title": "Globex"}))
    run(entity.create(type_="note", slug="other", frontmatter={"title": "Other"}, body="see [[Globx]] typo\n"))
    broken = run(graph.broken_refs())
    typo = next((b for b in broken if b["link_text"] == "Globx"), None)
    assert typo is not None
    assert any("globex" in s["uri"] for s in typo["suggested_targets"])


def test_walk_returns_neighbors(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    run(entity.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    run(entity.create(type_="decision", id_="0001", slug="one", parent="136", frontmatter={"title": "One", "parent": "136"}))
    result = run(graph.walk(type_="project", id_="136"))
    assert "kay://entity/project/136" in result.nodes
    assert len(result.nodes) >= 2  # at least the timeline + decision neighbors


# --- query (lean-mcp-surface D-1): folds list_/contains/backlinks/outgoing ---


def test_query_by_kind_folds_list(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    for i in range(3):
        run(entity.create(type_="project", id_=str(200 + i), slug=f"p{i}", frontmatter={"title": f"P{i}"}))
    page = run(graph.query(type_="project"))
    ids = {it.id for it in page.items}
    assert {"200", "201", "202"} <= ids
    assert all(it.type == "project" for it in page.items)


def test_query_by_parent_folds_contains(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    run(entity.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    run(entity.create(type_="decision", id_="0001", slug="one", parent="136", frontmatter={"title": "One", "parent": "136"}))
    run(entity.create(type_="decision", id_="0002", slug="two", parent="136", frontmatter={"title": "Two", "parent": "136"}))
    page = run(graph.query(parent="project/136"))
    adr_ids = {it.id for it in page.items if it.type == "decision"}
    assert {"1", "2"} <= adr_ids


def test_query_by_backlinks_of_folds_backlinks(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    run(entity.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    run(entity.create(type_="decision", id_="0001", slug="one", parent="136", frontmatter={"title": "One", "parent": "136"}))
    page = run(graph.query(backlinks_of="project/136"))
    assert any("decision" in it.uri or "timeline" in it.uri for it in page.items)


def test_query_by_outgoing_of_folds_outgoing(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    run(entity.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    run(entity.create(type_="decision", id_="0001", slug="one", parent="136", frontmatter={"title": "One", "parent": "136"}))
    page = run(graph.query(outgoing_of="decision/1"))
    # decision/1's contained_in edge targets the project.
    assert any(it.uri == "kay://entity/project/136" for it in page.items)


def test_query_where_filters_by_title(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    run(entity.create(type_="project", id_="300", slug="alpha", frontmatter={"title": "Alpha"}))
    run(entity.create(type_="project", id_="301", slug="beta", frontmatter={"title": "Beta"}))
    page = run(graph.query(type_="project", where={"title": "Alpha"}))
    assert {it.id for it in page.items} == {"300"}


def test_query_unknown_where_field_is_refused(tmp_path: Path) -> None:
    """04-loud-closed-world: a field no kind declares cannot match, so the query is
    refused with the reason instead of answering an empty page."""
    _, graph = _setup(tmp_path)
    with pytest.raises(ValidationError) as exc:
        run(graph.query(where={"secret": "x"}))
    assert exc.value.details["reason"] == "invalid_filter"


def test_query_paginates(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    for i in range(5):
        run(entity.create(type_="project", id_=str(400 + i), slug=f"p{i}", frontmatter={"title": f"P{i}"}))
    page1 = run(graph.query(type_="project", limit=2))
    assert len(page1.items) == 2
    assert page1.next_cursor is not None
    page2 = run(graph.query(type_="project", limit=2, cursor=page1.next_cursor))
    assert len(page2.items) == 2


# --- transitive containment end-to-end (graph-index D-D) ---------------------


def _seed_register_tree(entity: EntityRouter) -> None:
    """project → register → register_item: an item two levels below the project."""
    run(entity.create(type_="project", id_="134", slug="Globex Analytics-presale", frontmatter={"title": "Globex Analytics presale"}))
    run(entity.create(type_="decision", parent="134", slug="scope", frontmatter={"title": "Scope"}))
    run(entity.create(type_="register", parent="134", slug="risks", frontmatter={"title": "Risks"}))
    run(entity.create(type_="register_item", parent="register/risks", slug="scope-creep", frontmatter={"title": "Scope creep"}))


def test_contains_default_transitive_reaches_nested_children(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    _seed_register_tree(entity)
    children = run(graph.contains(type_="project", id_="134"))
    types_seen = {c["type"] for c in children}
    assert {"decision", "register", "register_item"} <= types_seen


def test_contains_one_level_mode_returns_only_direct_children(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    _seed_register_tree(entity)
    children = run(graph.contains(type_="project", id_="134", transitive=False))
    types_seen = {c["type"] for c in children}
    assert types_seen == {"decision", "register"}


def test_query_parent_default_transitive_reaches_nested_register_item(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    _seed_register_tree(entity)
    page = run(graph.query(parent="project/134", type_="register_item"))
    assert len(page.items) == 1
    assert page.items[0].title == "Scope creep"


def test_query_parent_one_level_opt_out_misses_nested_register_item(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    _seed_register_tree(entity)
    page = run(graph.query(parent="project/134", type_="register_item", transitive=False))
    assert page.items == []


def test_second_register_under_same_project_is_not_blocked_by_transitive_rollup(tmp_path: Path) -> None:
    """Cardinality enforcement must stay direct-children-only: a register is 0..n on
    project, so a second register must succeed even though the first register's nested
    register_item is now transitively "contained in" the project."""
    entity, graph = _setup(tmp_path)
    _seed_register_tree(entity)
    run(entity.create(type_="register", parent="134", slug="tasks", frontmatter={"title": "Tasks"}))
    children = run(graph.contains(type_="project", id_="134", transitive=False))
    assert {c["id"] for c in children if c["type"] == "register"} == {"risks", "tasks"}


def test_a_padded_id_reads_the_same_node_as_its_bare_form(tmp_path: Path) -> None:
    """ADR 0032: numeric ids are padding-insensitive everywhere, the four
    (type, id) read verbs included — `085` and `85` are one entity."""
    entity, graph = _setup(tmp_path)
    run(entity.create(type_="project", id_="85", slug="acme", frontmatter={"title": "Acme"}))
    run(entity.create(type_="decision", id_="0001", slug="one", parent="85", frontmatter={"title": "One", "parent": "85"}))

    assert run(graph.backlinks(type_="project", id_="085")) == run(graph.backlinks(type_="project", id_="85")) != []
    assert run(graph.contains(type_="project", id_="085")) == run(graph.contains(type_="project", id_="85")) != []
    assert run(graph.contained_in(type_="decision", id_="0001")) == run(graph.contained_in(type_="decision", id_="1")) != []
    padded, bare = run(graph.walk(type_="project", id_="085")), run(graph.walk(type_="project", id_="85"))
    assert padded.nodes == bare.nodes
    assert len(bare.nodes) >= 2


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
    run(entity.create(type_="note", frontmatter={"title": "Old market fact", "expires": "2020-01-01"}))
    run(entity.create(type_="note", frontmatter={"title": "Fresh fact", "expires": "2999-01-01"}))
    report = run(graph.validate_vault())
    expired = [row for row in report.schema_findings if row.check == "expired"]
    assert len(expired) == 1
    assert "old-market-fact" in expired[0].reason
    assert "2020-01-01" in expired[0].reason
    assert expired[0].severity == "warn"
