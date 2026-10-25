"""Tests for GraphRouter — read-only graph queries (graph-index spec)."""

from __future__ import annotations

import sys
import threading
from typing import TYPE_CHECKING, Any

from a2kay.routers.graph import GraphRouter
from a2kay.services.graph_store import GraphStore
from a2kay.services.search.index import SearchStore
from a2kay.services.validation import ValidationService
from tests._helpers import decider, run
from tests._vault import init_and_build
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

    from a2kay.routers.entity import EntityRouter


def _setup(tmp_path: Path) -> tuple[EntityRouter, GraphRouter]:
    v = build_vault(tmp_path)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    validation = ValidationService(schemas=ontology, ref_resolver=graph)
    entity = v.entity_router()
    graph_router = GraphRouter(graph=graph, validation=validation, vault=layout.vault_root)
    return entity, graph_router


def test_backlinks_filter_by_origin(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    run(entity.create(type_="project", id_="136", title="a2kay", body="Notes.\n"))
    run(entity.create(type_="decision", fields=decider(entity), id_="0001", parent="project/136", title="One", body="Notes.\n"))
    contained = run(graph.backlinks(type_="project", id_="136", origin="contained_in"))
    assert all(e["origin"] == "contained_in" for e in contained)
    assert any("decision" in e["source_uri"] or "timeline" in e["source_uri"] for e in contained)


def test_broken_refs_carry_fuzzy_suggestions(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    entity = v.entity_router()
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
    """project → register → list_item: an item two levels below the project."""
    run(entity.create(type_="project", id_="134", title="Acme presale", body="Notes.\n"))
    run(entity.create(type_="decision", fields=decider(entity), parent="project/134", title="Scope", body="Notes.\n"))
    run(entity.create(type_="list", parent="project/134", title="Risks", body="Notes.\n"))
    run(entity.create(type_="list_item", parent="list/risks", title="Scope creep", body="Notes.\n"))


# --- a fact past its expiry date (ontology-v2: an assessment's `expires`) -----------


def _setup_with_expiring_notes(tmp_path: Path) -> tuple[EntityRouter, GraphRouter]:
    v = build_vault(tmp_path)
    path = v.layout.ontology_dir / "note.yml"
    path.write_text(path.read_text(encoding="utf-8").rstrip("\n") + "\n  - name: expires\n    type: datetime\n", encoding="utf-8")
    v.ontology.load()
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    entity = v.entity_router()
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


_FIND_CALLS: list[dict[str, Any]] = [
    {"text": "tide tables"},
    {"text": "tide tables", "order": "title"},
    {"text": ["tide tables", "harbor budget"], "limit": 1},
    {"text": "volcano"},
    {"type_": "project"},
    {"type_": "project", "where": {"status": "active"}, "counts": ["status"]},
    {"parent": "/"},
    {"backlinks_of": "Harbor migration"},
    {"queries": [{"text": "quay"}, {"type": "project"}, {"text": "crane budget"}]},
]


def test_find_reads_the_graph_and_the_index_off_the_event_loop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Thread identity, not timing (a2kay-6x01.48): every sqlite read a find makes — text, structured, ordered, paged,
    batched — runs in a worker thread, so a slow read cannot stall /healthz or a write on the loop."""
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    for title, body in {
        "Harbor migration": "The tide tables lag.",
        "Quay repairs": "Fix the budget for the quay.",
        "Crane audit": "A budget.",
    }.items():
        run(c.entity_router.create(type_="project", title=title, body=f"## Notes\n{body}\n"))
    run(c.retrieval.ensure_search(c.write_scope.guard))
    while c.search.embed_pending():  # a dense leg to read too
        pass
    on_loop: list[str] = []

    def watch(cls: type, name: str, loop_ident: int) -> None:
        real = getattr(cls, name)

        def checked(self: Any, *args: Any, **kwargs: Any) -> Any:
            if threading.get_ident() == loop_ident:
                caller = sys._getframe(1)
                on_loop.append(f"{cls.__name__}.{name} < {caller.f_code.co_name} < {caller.f_back.f_code.co_name if caller.f_back else ''}")
            return real(self, *args, **kwargs)

        monkeypatch.setattr(cls, name, checked)

    async def scenario() -> None:
        loop_ident = threading.get_ident()
        for cls, name in [(GraphStore, "_exec"), (SearchStore, "_rows"), (SearchStore, "_row")]:
            watch(cls, name, loop_ident)
        for call in _FIND_CALLS:
            page = await c.graph_router.query(**call)
            cursor = getattr(page, "next_cursor", None)
            if cursor is not None:  # the second page restores the head the first carried
                await c.graph_router.query(**{**call, "cursor": cursor})

    run(scenario())
    assert on_loop == []
