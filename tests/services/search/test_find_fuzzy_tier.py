"""``find``'s related tier (find-fuzzy-tier).

The exact tiers and ``total`` stay as they are; the related tier fills the page after them,
fuses the caller's other phrasings, reads the graph for entities a question names, and is
ordered by the reranker. Rows of a text query carry passages (with the section ``read``
opens) and the entities linked to them.

The index here is cold (nothing embedded), so nothing loads the embedding model; the
reranker is the suite's stub (``tests/conftest.py``) unless a test sets its own.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import pytest

from a2kay.services.search import rerank
from tests._vault import init_and_build

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from a2kay.app import Components


def run(coro: Any) -> Any:
    return asyncio.run(coro)


@pytest.fixture
def c(tmp_path: Path) -> Components:
    return init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", pack="k")


def _rows(page: Any) -> list[tuple[str, str | None]]:
    return [(row.ref, row.match) for row in page.items]


def test_the_related_tier_fills_the_page_after_the_text_rows_and_is_not_counted(c: Components) -> None:
    run(c.entity_router.create(type_="capture", id_="1", title="Pool sizing", body="The connection pool holds twenty."))
    run(c.entity_router.create(type_="capture", id_="2", title="Swimming pool rota", body="Who cleans the pool on Fridays."))
    page = run(c.graph_router.query(text="connection pool"))
    assert _rows(page)[0] == ("capture/1", "text")
    assert ("capture/2", "related") in _rows(page)
    assert page.total == 1


def test_an_identifier_never_gets_a_related_tier(c: Components) -> None:
    run(c.entity_router.create(type_="research", id_="3", title="Gateway cache", fields={"aliases": ["R-204"]}, body="R-204 TTL."))
    page = run(c.graph_router.query(text="R-204"))
    assert {m for _, m in _rows(page)} == {"name"}


def test_other_phrasings_widen_only_the_related_tier(c: Components) -> None:
    run(c.entity_router.create(type_="capture", id_="1", title="Merge offline edits with CRDTs", body="Each handset keeps a CRDT log."))
    run(c.entity_router.create(type_="capture", id_="2", title="Cache catalogue for five minutes", body="Gateway TTL of 300 s."))
    alone = run(c.graph_router.query(text="replica divergence"))
    assert "capture/1" not in [r for r, _ in _rows(alone)]
    both = run(c.graph_router.query(text=["replica divergence", "CRDT"]))
    assert ("capture/1", "related") in _rows(both)
    assert both.total == 0  # the first phrasing alone decides the exact tiers and the count


def test_a_blank_or_repeated_phrasing_is_dropped(c: Components) -> None:
    run(c.entity_router.create(type_="capture", id_="1", title="Merge offline edits with CRDTs", body="CRDT log."))
    page = run(c.graph_router.query(text=["  CRDT ", "", "CRDT"]))
    assert _rows(page)[0][0] == "capture/1"


def test_the_graph_answers_a_question_about_what_a_named_person_owns(c: Components) -> None:
    run(c.entity_router.create(type_="person", id_="1", title="Robin Vale"))
    run(c.entity_router.create(type_="project", id_="1", title="Harbor offline sync", body="Owned by [[person/1|Robin Vale]]."))
    run(c.entity_router.create(type_="project", id_="2", title="Pricing tiers", body="No owner yet."))
    run(c.entity_router.create(type_="decision", title="SQLite on the handset", parent="project/1"))
    run(c.entity_router.create(type_="decision", title="Three plans", parent="project/2"))
    refs = [r for r, _ in _rows(run(c.graph_router.query(text="decisions in projects Robin owns")))]
    decisions = [r for r in refs if r.startswith("decision/")]
    assert decisions
    assert run(c.entity_router.read(ref=decisions[0])).title == "SQLite on the handset"


def test_the_reranker_orders_the_related_tier(c: Components, monkeypatch: pytest.MonkeyPatch) -> None:
    def prefers_zebra(_question: str, passages: Sequence[str], _model: str = rerank.DEFAULT) -> list[float]:
        return [1.0 if "zebra" in p else 0.1 for p in passages]

    monkeypatch.setattr(rerank, "score", prefers_zebra)
    run(c.entity_router.create(type_="capture", id_="1", title="Stripes", body="Stripes on a shirt, stripes on a flag."))
    run(c.entity_router.create(type_="capture", id_="2", title="Savanna", body="A zebra has stripes."))
    page = run(c.graph_router.query(text="animal stripes"))
    related = [r for r, m in _rows(page) if m == "related"]
    assert related[0] == "capture/2"


def test_a_row_shows_passages_with_the_section_read_opens_and_its_linked_entities(c: Components) -> None:
    run(c.entity_router.create(type_="project", id_="1", title="Checkout"))
    body = "Intro.\n\n## Pool sizing\n\nThe connection pool holds twenty.\n"
    created = run(c.entity_router.create(type_="decision", title="Twenty connections", parent="project/1", body=body))
    row = run(c.graph_router.query(text="connection pool")).items[0]
    assert row.ref == created.ref
    assert row.passages
    assert row.passages[0].section == "pool-sizing"
    assert "twenty" in run(c.entity_router.read(ref=row.ref, section=row.passages[0].section)).body
    assert row.related
    assert (row.related[0].ref, row.related[0].type, row.related[0].edge) == ("project/1", "project", "contained_in")


def test_a_one_word_lookup_that_matches_is_not_padded(c: Components) -> None:
    run(c.entity_router.create(type_="capture", id_="1", title="Kickoff", body="Fabrikam joined the call."))
    run(c.entity_router.create(type_="capture", id_="2", title="Unrelated", body="A call about the garden."))
    page = run(c.graph_router.query(text="Fabrikam"))
    assert _rows(page) == [("capture/1", "text")]
