"""Relations between the fields of one response (docs/research/result-aggregation-audit.md).

Each test asserts a relation, not a value: a count agrees with the rows it describes, under
the principal that asked. The CLI sees everything; ``mcp:test`` is an agent's view.
"""

from __future__ import annotations

from contextlib import nullcontext
from typing import TYPE_CHECKING

import pytest

from a2kay.core.calls.call_context import Call, entered
from a2kay.core.uri import parse as parse_uri
from a2kay.wire.models import Sensitive
from tests._helpers import as_str, decider, run, walk_pages
from tests._vault import init_and_build
from tests.sensitivity._rig import build as build_rig

if TYPE_CHECKING:
    from contextlib import AbstractContextManager
    from pathlib import Path

    from a2kay.app import Components

MCP = Call(principal="mcp:test")


@pytest.fixture
def c(tmp_path: Path) -> Components:
    return init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", plugin="numbered")


def _children_counted(link_counts: dict[str, int] | None) -> int:
    return sum(n for key, n in (link_counts or {}).items() if key.startswith("in:") and key.endswith(":contained_in"))


# --- read: child counts (R7) ---------------------------------------------------------------


@pytest.mark.parametrize("level", ["restricted", "private"])
def test_read_counts_the_children_find_lists(tmp_path: Path, level: str) -> None:
    """``read.link_counts``, ``find(parent)`` and the row's ``children`` count one set (D7)."""
    rig = build_rig(tmp_path)
    e, g = rig.c.entity_router, rig.c.graph_router
    normal = rig.refs["normal"]
    run(e.create(type_="decision", title="Hidden call", parent=normal, fields={**decider(e), "sensitivity": level}, body="x\n"))
    with entered(MCP):
        read = run(e.read(ref=normal))
        listed = run(g.query(parent=normal, transitive=False))
        row = next(r for r in run(g.query(type_="project")).items if r.ref == normal)
    assert _children_counted(read.link_counts) == listed.total == row.children == 2


def test_the_cli_counts_every_child(tmp_path: Path) -> None:
    rig = build_rig(tmp_path)
    e, g = rig.c.entity_router, rig.c.graph_router
    normal = rig.refs["normal"]
    run(e.create(type_="decision", title="Hidden call", parent=normal, fields={**decider(e), "sensitivity": "restricted"}, body="x\n"))
    read = run(e.read(ref=normal))
    listed = run(g.query(parent=normal, transitive=False))
    assert _children_counted(read.link_counts) == listed.total == 3


# --- intro: stats (R6, R8) -----------------------------------------------------------------


def test_intro_stats_partition_the_entities(c: Components) -> None:
    """What the agent is shown plus what it is told is withheld is what the CLI counts."""
    run(c.entity_router.create(type_="org", id_="12", title="Acme"))
    run(
        c.entity_router.create(
            type_="person",
            id_="5",
            title="Robin",
            fields={"sensitivity": "private", "employment": [{"company": "[[org/12]]", "role": "Engineer"}]},
        )
    )
    full = run(c.meta_router.intro(view="stats")).stats
    with entered(MCP):
        agent = run(c.meta_router.intro(view="stats")).stats
    assert full is not None
    assert agent is not None
    assert agent.nodes_total + sum((agent.sensitive or {}).values()) == full.nodes_total == 2


def test_intro_broken_refs_count_the_listing(tmp_path: Path) -> None:
    """A broken link written by an entity the caller cannot see is not counted (D7)."""
    rig = build_rig(tmp_path)
    secret = run(rig.c.entity_router.create(type_="note", title="Secret", fields={"sensitivity": "restricted"})).ref
    open_ = run(rig.c.entity_router.create(type_="note", title="Open")).ref
    # a2kay refuses a write that adds a broken link; a file edited outside it is where one comes from.
    for ref, link in ((secret, "Nowhere Inc"), (open_, "Elsewhere Ltd")):
        path = rig.c.layout.vault_root / rig.c.entity_store.locate(parse_uri(f"kay://entity/{ref}"))
        path.write_text(path.read_text(encoding="utf-8") + f"See [[{link}]].\n", encoding="utf-8")
    run(rig.c.admin_router.reconcile())
    counted: dict[str, int] = {}
    for name, scope in (("cli", nullcontext()), ("mcp", entered(MCP))):
        with scope:
            stats = run(rig.c.meta_router.intro(view="stats")).stats
            listed = run(rig.c.graph_router.broken_refs())
        assert stats is not None
        assert stats.broken_refs == len(listed)
        counted[name] = stats.broken_refs
    assert counted == {"cli": 2, "mcp": 1}


# --- find: one page's fields over one result (R1-R3, R9, R10) --------------------------------


@pytest.fixture(scope="module")
def shared(tmp_path_factory: pytest.TempPathFactory) -> Components:
    """One vault for the read-only matrix: every tier, a container, sensitive matches, a wide facet."""
    root = tmp_path_factory.mktemp("invariants")
    c = init_and_build("kay-demo", vault_root=root / "vault", config_root=root / "config", plugin="numbered")
    e = c.entity_router
    run(e.create(type_="project", id_="1", title="Checkout", body="The checkout service."))
    run(e.create(type_="inbox", id_="100", title="connection pool", body="Named exactly."))
    for i in range(1, 6):
        run(
            e.create(
                type_="inbox", id_=str(i), title=f"Sizing {i}", body="The connection pool holds twenty.", fields={"subtype": f"st{i:02d}"}
            )
        )
    run(e.create(type_="person", id_="1", title="Zephyrine Zz"))
    for i in range(6, 9):
        run(
            e.create(
                type_="decision",
                fields={"decided_by": "person/1", "source_lost": "fixture"},
                id_=str(i),
                title=f"Pool limit {i}",
                parent="project/1",
                body="Raise the connection pool limit.",
            )
        )
    for i in range(9, 12):
        run(
            e.create(type_="inbox", id_=str(i), title=f"Rota {i}", body="Who cleans the pool on Fridays.", fields={"subtype": f"st{i:02d}"})
        )
    for i in range(12, 35):
        run(e.create(type_="inbox", id_=str(i), title=f"Zephyrine a{i:02d}", fields={"subtype": f"st{i:02d}"}))
    run(e.create(type_="inbox", id_="40", title="Private pool", body="The connection pool is private.", fields={"sensitivity": "private"}))
    run(
        e.create(
            type_="inbox", id_="41", title="Restricted pool", body="The connection pool is sealed.", fields={"sensitivity": "restricted"}
        )
    )
    return c


#: text variants: name only, text only, related only, mixed (name, text and related).
TEXTS = {"name": "Zephyrine", "text": "cleans Fridays", "related": "zzqx pool", "mixed": "connection pool"}
FILTERS: dict[str, dict[str, str]] = {"none": {}, "type": {"type_": "inbox"}, "parent": {"parent": "project/1"}}
FACETS = {"none": None, "column": "type", "wide": "subtype", "list": "about"}
PRINCIPALS = {"cli": None, "mcp": MCP}


def _scope(principal: Call | None) -> AbstractContextManager[object]:
    return entered(principal) if principal is not None else nullcontext()


#: Every pair of axis values meets in at least one row: a pairwise cover of the 720-row
#: product, which killed no mutant the suite with these 20 rows misses.
PAIRWISE: list[tuple[str | None, str, str | None, str, str, int]] = [
    (None, "none", "title", "wide", "mcp", 20),
    (None, "parent", "title", "column", "mcp", 3),
    (None, "parent", "title", "list", "cli", 3),
    (None, "type", None, "none", "mcp", 1),
    ("mixed", "none", "title", "column", "mcp", 3),
    ("mixed", "parent", "title", "wide", "cli", 1),
    ("mixed", "type", None, "list", "mcp", 20),
    ("mixed", "type", None, "none", "cli", 3),
    ("name", "none", None, "list", "cli", 20),
    ("name", "none", "title", "column", "cli", 1),
    ("name", "parent", None, "wide", "mcp", 20),
    ("name", "type", "title", "none", "cli", 3),
    ("related", "none", None, "list", "cli", 1),
    ("related", "none", None, "wide", "mcp", 3),
    ("related", "parent", "title", "none", "cli", 20),
    ("related", "type", "title", "column", "cli", 20),
    ("text", "none", "title", "none", "cli", 20),
    ("text", "parent", None, "column", "mcp", 3),
    ("text", "type", "title", "list", "cli", 20),
    ("text", "type", "title", "wide", "cli", 1),
]


@pytest.mark.parametrize(("text", "flt", "order", "facet", "principal", "limit"), PAIRWISE)
def test_every_find_page_keeps_its_invariants(
    shared: Components, *, text: str | None, flt: str, order: str | None, facet: str, principal: str, limit: int
) -> None:
    column = FACETS[facet]
    counts = [column] if column else None
    words = TEXTS[text] if text is not None else None

    def call(cursor: str | None) -> object:
        with _scope(PRINCIPALS[principal]):
            query = shared.graph_router.query(
                text=words,
                type_=FILTERS[flt].get("type_"),
                parent=FILTERS[flt].get("parent"),
                order=order,
                counts=counts,
                limit=limit,
                cursor=cursor,
            )
            return run(query)

    rows = walk_pages(call, limit=limit, single_valued_facet=facet in {"column", "wide"})
    if order is not None:
        assert all(r.get("match") != "related" for r in rows), "an ordered find has no related row"


@pytest.mark.parametrize("text", list(TEXTS))
def test_the_exact_rows_a_query_pages_through_do_not_depend_on_limit(shared: Components, text: str) -> None:
    """R2: the fill decision never depends on the cursor's offset; ``limit`` only cuts."""

    def exact(limit: int) -> list[str]:
        rows = walk_pages(lambda cursor: run(shared.graph_router.query(text=TEXTS[text], limit=limit, cursor=cursor)), limit=limit)
        return [as_str(r["ref"]) for r in rows if r.get("match") != "related"]

    walks = {limit: exact(limit) for limit in (1, 2, 3, 20)}
    assert all(w == walks[20] for w in walks.values()), walks


def test_related_rows_are_counted_beside_total_never_in_it(shared: Components) -> None:
    """R1, R1b: no entity holds the words; the related rows are counted as ``related``, over
    every page of the query, and the cursor leads to the rest of them."""
    page = run(shared.graph_router.query(text=TEXTS["related"], limit=3, counts=["type"]))
    assert page.total == 0
    assert {r.match for r in page.items} == {"related"}
    assert page.related is not None
    assert page.related >= len(page.items) == 3
    assert (page.next_cursor is not None) == (page.related > 3)
    assert page.counts is not None
    assert page.counts[0].values == []


def test_every_page_of_a_question_carries_the_same_related_count(shared: Components) -> None:
    """find-one-ranking: a question's related rows sit among its text rows; ``related`` says
    how many the whole walk returns, on every page."""
    first = run(shared.graph_router.query(text=TEXTS["mixed"], limit=2))
    assert first.next_cursor is not None
    rows = walk_pages(lambda cursor: run(shared.graph_router.query(text=TEXTS["mixed"], limit=2, cursor=cursor)), limit=2)
    assert sum(1 for r in rows if r.get("match") == "related") == (first.related or 0)


def test_withheld_is_what_the_opt_in_adds(shared: Components) -> None:
    """``total + withheld`` below private is the total a private opt-in sees (D7, D8)."""
    with entered(MCP):
        plain = run(shared.graph_router.query(text=TEXTS["mixed"]))
        opted = run(shared.graph_router.query(text=TEXTS["mixed"], sensitive=Sensitive(level="private", reason="test")))
    assert plain.withheld == 1
    assert plain.total + plain.withheld == opted.total
    assert opted.withheld is None


def test_a_wide_facet_says_it_was_cut(shared: Components) -> None:
    """R3: more than 20 values; the counts cover less than ``total`` and say so."""
    page = run(shared.graph_router.query(type_="inbox", counts=["subtype"], limit=1))
    assert page.counts is not None
    assert len(page.counts[0].values) == 20
    assert page.counts[0].truncated is True
    narrow = run(shared.graph_router.query(type_="decision", counts=["type"], limit=1))
    assert narrow.counts is not None
    assert narrow.counts[0].truncated is None
    assert sum(v.count for v in narrow.counts[0].values) == narrow.total


def test_the_name_tier_is_filtered_before_any_cut(shared: Components) -> None:
    """R10: twenty-odd inbox items start with the text; the one person still answers."""
    page = run(shared.graph_router.query(text="Zephyr", type_="person"))
    assert [(r.ref, r.match) for r in page.items] == [("person/1", "name")]
    assert page.total == 1
    every = run(shared.graph_router.query(text="Zephyr", limit=100))
    assert every.total == sum(1 for r in every.items if r.match == "name") == 24


# --- find: paging across a write (R9) --------------------------------------------------------


def test_a_name_match_written_between_pages_repeats_nothing(c: Components) -> None:
    for i in range(1, 4):
        run(c.entity_router.create(type_="inbox", id_=str(i), title=f"Sizing {i}", body="The connection pool holds twenty."))
    first = run(c.graph_router.query(text="connection pool", limit=2))
    run(c.entity_router.create(type_="inbox", id_="9", title="connection pool", body="Named exactly."))
    second = run(c.graph_router.query(text="connection pool", limit=2, cursor=first.next_cursor))
    a, b = [r.ref for r in first.items], [r.ref for r in second.items]
    # The three inbox items tie on text; their order among themselves is unspecified, so the
    # invariant is the set: nothing repeats, nothing is skipped, the late write stays out.
    assert not set(a) & set(b)
    assert set(a) | set(b) == {"inbox/1", "inbox/2", "inbox/3"}


def test_a_text_match_written_between_pages_repeats_nothing(c: Components) -> None:
    for i in range(1, 5):
        run(c.entity_router.create(type_="inbox", id_=str(i), title=f"Sizing {i}", body="The connection pool holds twenty."))
    first = run(c.graph_router.query(text="connection pool", limit=2))
    body = "connection pool, connection pool: the connection pool again.\n"
    run(c.entity_router.create(type_="inbox", id_="9", title="Pool notes", body=body))
    second = run(c.graph_router.query(text="connection pool", limit=2, cursor=first.next_cursor))
    a, b = [r.ref for r in first.items], [r.ref for r in second.items]
    assert not set(a) & set(b), f"page 2 repeats {set(a) & set(b)}"


# --- graph.edges and search (R4, R5) ---------------------------------------------------------


def test_graph_edges_never_pages_an_empty_page_with_a_cursor(tmp_path: Path) -> None:
    rig = build_rig(tmp_path)
    pages: list[tuple[int, bool]] = []
    cursor = None
    with entered(MCP):
        while True:
            page = run(rig.c.graph_router.edges(edge_type="mention", limit=1, cursor=cursor))
            pages.append((len(page.items), page.next_cursor is not None))
            cursor = page.next_cursor
            if cursor is None:
                break
    assert all(n == 1 for n, _ in pages[:-1]), pages
    assert all(n > 0 or not more for n, more in pages), pages


def test_search_total_counts_only_the_entities_it_can_return(c: Components) -> None:
    run(c.entity_router.create(type_="inbox", id_="1", title="Quokka", body="The quokka census."))
    (c.layout.vault_root / "loose-note.md").write_text("# Loose\n\nAnother quokka census.\n", encoding="utf-8")
    run(c.admin_router.reindex())
    page = run(c.search_router.search(query="quokka census", limit=8))
    assert page.total == sum(1 for h in page.items if h.match in {"name", "text"}) == 1


def test_a_text_pages_cursor_stays_short_and_the_next_page_still_follows(c: Components) -> None:
    """The cursor carried a question's ranked head, up to 30 refs: 600 to 900 characters an agent paid for on every
    page. The head stays on the server; a cursor is a position (a2kay-ba8o.56)."""
    for i in range(1, 41):
        run(c.entity_router.create(type_="note", title=f"Sizing notes for the harbour pool {i}", body="The connection pool holds twenty."))
    run(c.retrieval.ensure_search(c.write_scope.guard))
    first = run(c.graph_router.query(text="connection pool sizing", limit=5))
    assert first.next_cursor is not None
    assert len(first.next_cursor) < 160, len(first.next_cursor)
    second = run(c.graph_router.query(text="connection pool sizing", limit=5, cursor=first.next_cursor))
    assert second.items
    assert not {r.ref for r in first.items} & {r.ref for r in second.items}
