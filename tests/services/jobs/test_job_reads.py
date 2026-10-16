"""A job reads edges and search results in sets (job-reads).

The evidence matcher becomes a job (a2kay-dhl), and a job reaches a2kay only through
the spoke. Over per-entity reads it would need one call per statement; these are the
set-oriented reads that replace them, with no SQL or store handle reaching the job.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from a2kay.core.sensitivity import FULL
from a2kay.jobsdk.ctx import JobContext, LoopbackCtx
from a2kay.routers.graph import GraphRouter
from a2kay.services.graph_store import Edge, GraphStore, Node
from a2kay.services.search.index import SearchStore
from a2kay.services.search.query import search
from a2kay.services.validation import ValidationService
from a2kay.wire.models import EdgeRow, EntityRow, SearchHit
from tests._helpers import run, statements_field

if TYPE_CHECKING:
    from pathlib import Path

    from page_tsv import Page

from a2kay.core.schema import EntityType, IdSpec


def _router(tmp_path: Path) -> tuple[GraphRouter, GraphStore]:
    graph = GraphStore.open(tmp_path / "graph.sqlite")
    # The query checks `type` against the ontology (04-loud-closed-world), so the kinds
    # these hand-built nodes claim must be registered.
    company = EntityType(
        id=IdSpec(type="number"),
        name="company",
        file_pattern="Companies/{n:03}-{slug}/README.md",
        shape="container",
        fields=(statements_field(),),
    )
    return GraphRouter(graph=graph, validation=ValidationService(schemas={"company": company}), vault=tmp_path), graph


def _statements(graph: GraphStore, n: int, with_evidence: int) -> None:
    graph.upsert_node(Node(uri="kay://entity/company/1", type="company", id="1", title="Acme", path="Companies/001-acme/README.md"))
    graph.upsert_node(Node(uri="kay://entity/source/1", type="source", id="1", title="Offer", path="Sources/offer.md"))
    for i in range(n):
        uri = f"kay://entity/company/1#statement-{i:03}"
        graph.upsert_node(
            Node(uri=uri, type="statement", id=f"1#statement-{i:03}", title=f"claim {i}", derived_from="kay://entity/company/1")
        )
        if i < with_evidence:
            graph.upsert_edge(
                Edge(
                    source_uri=uri,
                    edge_type="evidence",
                    key="0",
                    text="Offer",
                    origin="frontmatter_ref",
                    target_uri="kay://entity/source/1",
                )
            )
    graph.upsert_edge(
        Edge(
            source_uri="kay://entity/company/1",
            edge_type="references",
            key="0",
            text="Offer",
            origin="wikilink",
            target_uri="kay://entity/source/1",
        )
    )


def test_all_evidence_edges_in_one_page(tmp_path: Path) -> None:
    router, graph = _router(tmp_path)
    _statements(graph, 300, with_evidence=40)

    page = run(router.edges(edge_type="evidence", limit=500))

    assert len(page.items) == 40
    assert page.next_cursor is None
    assert {e.edge_type for e in page.items} == {"evidence"}
    assert page.items[0].target_uri == "kay://entity/source/1"
    assert page.items[0].text == "Offer"


def test_edges_page_and_filter_by_source_kind(tmp_path: Path) -> None:
    router, graph = _router(tmp_path)
    _statements(graph, 5, with_evidence=5)

    first = run(router.edges(edge_type="evidence", limit=3))
    rest = run(router.edges(edge_type="evidence", limit=3, cursor=first.next_cursor))
    from_companies = run(router.edges(edge_type="evidence", source_type="company", limit=10))

    assert len(first.items) == 3
    assert first.next_cursor is not None
    assert [e.source_uri for e in [*first.items, *rest.items]] == [f"kay://entity/company/1#statement-{i:03}" for i in range(5)]
    assert rest.next_cursor is None
    assert from_companies.items == []


def test_a_summary_names_the_owner_of_an_inline_item(tmp_path: Path) -> None:
    router, graph = _router(tmp_path)
    _statements(graph, 1, with_evidence=0)

    page = run(router.query(type_="statement"))
    (company,) = run(router.query(type_="company")).items

    assert page.items[0].derived_from == "company/1"
    assert company.derived_from is None


class _FakeSpoke:
    def __init__(self, responses: dict[str, Any]) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self._responses = responses

    def invoke(self, name: str, /, **kwargs: Any) -> Any:
        self.calls.append((name, kwargs))
        return self._responses.get(name)


def test_loopback_ctx_reads_edges_and_searches_over_the_spoke() -> None:
    edge = {
        "source_uri": "kay://entity/company/1#statement-000",
        "edge_type": "evidence",
        "target_uri": "kay://entity/source/1",
        "text": "Offer",
        "origin": "frontmatter_ref",
    }
    hit = {"ref": "statement/1#statement-000", "type": "statement", "snippet": "x", "score": 1.0}
    spoke = _FakeSpoke({"graph_edges": {"items": [edge], "next_cursor": None}, "search_search": {"items": [hit], "next_cursor": None}})
    ctx = LoopbackCtx(spoke=spoke)

    edges: Page[EdgeRow] = ctx.graph.edges(edge_type="evidence", limit=500)
    hits: Page[SearchHit] = ctx.search("Acme", kinds=["statement"], mode="lex")

    assert isinstance(edges.items[0], EdgeRow)
    assert isinstance(hits.items[0], SearchHit)
    assert spoke.calls == [
        ("graph_edges", {"edge_type": "evidence", "source_type": None, "limit": 500, "cursor": None}),
        ("search_search", {"query": "Acme", "kinds": ["statement"], "mode": "lex", "limit": 8}),
    ]


def test_direct_ctx_searches_through_the_search_router() -> None:
    class _Search:
        async def search(self, **kwargs: Any) -> Any:
            self.kwargs = kwargs
            return "page"

    router = _Search()
    ctx = JobContext(entity_router=object(), graph_router=object(), meta_router=object(), search_router=router)  # type: ignore[arg-type]

    assert ctx.search("Acme", kinds=["statement"], mode="lex", limit=3) == "page"
    assert router.kwargs == {"query": "Acme", "kinds": ["statement"], "mode": "lex", "limit": 3}


@pytest.mark.model
def test_search_restricted_to_statements(tmp_path: Path) -> None:
    v = tmp_path / "vault"
    (v / "Projects" / "7-acme").mkdir(parents=True)
    (v / "Projects" / "7-acme" / "README.md").write_text("---\ntype: project\ntitle: Acme\n---\n# Acme\nRollout notes.\n", encoding="utf-8")
    (v / "Projects" / "8-other").mkdir(parents=True)
    (v / "Projects" / "8-other" / "README.md").write_text(
        '---\ntype: project\ntitle: Other\nstatements:\n  - content: "Robin works at Acme"\n---\n# Other\n', encoding="utf-8"
    )
    schemas = {
        "project": EntityType(
            id=IdSpec(type="number"),
            name="project",
            file_pattern="Projects/{id}-{slug}/README.md",
            shape="container",
            fields=(statements_field(),),
        )
    }
    store = SearchStore.open(tmp_path / "search.sqlite")
    store.build(v, schemas)

    hits = search(store, "Acme", 10, kinds=["statement"], mode="lex", visibility=FULL).hits

    assert hits
    assert {h.type for h in hits} == {"statement"}
    store.close()


def test_a_row_carries_no_file_and_drops_its_unset_members() -> None:
    row = EntityRow(ref="statement/1#statement-000", type="statement", id="1#statement-000", derived_from="company/1")
    assert row.model_dump() == {
        "ref": "statement/1#statement-000",
        "type": "statement",
        "id": "1#statement-000",
        "derived_from": "company/1",
    }
