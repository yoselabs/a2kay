"""``find``'s related tier (find-fuzzy-tier).

The exact tiers and ``total`` stay as they are; a question ranks text and related rows together,
fuses the caller's other phrasings, reads the graph for entities a question names, and is
ordered by the reranker. Rows of a text query carry passages (with the section ``read``
opens) and the entities linked to them.

The index here is cold (nothing embedded), so nothing loads the embedding model; the
reranker is the suite's stub (``tests/conftest.py``) unless a test sets its own.
"""

from __future__ import annotations

import asyncio
import threading
from typing import TYPE_CHECKING, Any

import pytest

from a2kay.services.retrieval import NEIGHBOUR_ROWS, PASSAGE_CHARS
from a2kay.services.search import embed, fuzzy, rerank
from tests._helpers import decider, run, walk_pages
from tests._vault import init_and_build

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from a2kay.app import Components


@pytest.fixture
def c(tmp_path: Path) -> Components:
    return init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", plugin="numbered")


def _rows(page: Any) -> list[tuple[str, str | None]]:
    return [(row.ref, row.match) for row in page.items]


def test_the_related_tier_fills_the_page_after_the_text_rows_and_is_not_counted(c: Components) -> None:
    run(c.entity_router.create(type_="inbox", id_="1", title="Pool sizing", body="The connection pool holds twenty."))
    run(c.entity_router.create(type_="inbox", id_="2", title="Swimming pool rota", body="Who cleans the pool on Fridays."))
    page = run(c.graph_router.query(text="connection pool"))
    assert _rows(page)[0] == ("inbox/1", "text")
    assert ("inbox/2", "related") in _rows(page)
    assert page.total == 1
    assert page.related == sum(1 for _, m in _rows(page) if m == "related") >= 1


def test_an_identifier_never_gets_a_related_tier(c: Components) -> None:
    run(c.entity_router.create(type_="research", id_="3", title="Gateway cache", fields={"aliases": ["R-204"]}, body="R-204 TTL."))
    page = run(c.graph_router.query(text="R-204"))
    assert {m for _, m in _rows(page)} == {"name"}


def test_other_phrasings_widen_only_the_related_tier(c: Components) -> None:
    run(c.entity_router.create(type_="inbox", id_="1", title="Merge offline edits with CRDTs", body="Each handset keeps a CRDT log."))
    run(c.entity_router.create(type_="inbox", id_="2", title="Cache catalogue for five minutes", body="Gateway TTL of 300 s."))
    alone = run(c.graph_router.query(text="replica divergence"))
    assert "inbox/1" not in [r for r, _ in _rows(alone)]
    both = run(c.graph_router.query(text=["replica divergence", "CRDT"]))
    assert ("inbox/1", "related") in _rows(both)
    assert both.total == 0  # the first phrasing alone decides the exact tiers and the count
    assert both.related == len(both.items)


def test_a_blank_or_repeated_phrasing_is_dropped(c: Components) -> None:
    run(c.entity_router.create(type_="inbox", id_="1", title="Merge offline edits with CRDTs", body="CRDT log."))
    page = run(c.graph_router.query(text=["  CRDT ", "", "CRDT"]))
    assert _rows(page)[0][0] == "inbox/1"


def test_the_graph_answers_a_question_about_what_a_named_person_owns(c: Components) -> None:
    run(c.entity_router.create(type_="person", id_="1", title="Robin Vale"))
    run(c.entity_router.create(type_="project", id_="1", title="Harbor offline sync", body="Owned by [[person/1|Robin Vale]]."))
    run(c.entity_router.create(type_="project", id_="2", title="Pricing tiers", body="No owner yet."))
    run(
        c.entity_router.create(
            type_="decision", fields=decider(c.entity_router), title="SQLite on the handset", parent="project/1", body="Notes.\n"
        )
    )
    run(c.entity_router.create(type_="decision", fields=decider(c.entity_router), title="Three plans", parent="project/2", body="Notes.\n"))
    refs = [r for r, _ in _rows(run(c.graph_router.query(text="decisions in projects Robin owns")))]
    decisions = [r for r in refs if r.startswith("decision/")]
    assert decisions
    assert run(c.entity_router.read(ref=decisions[0])).title == "SQLite on the handset"


def test_the_reranker_is_off_unless_asked_for(c: Components, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _counting_reranker(monkeypatch)
    run(c.entity_router.create(type_="inbox", id_="1", title="Stripes", body="Stripes on a shirt, stripes on a flag."))
    run(c.entity_router.create(type_="inbox", id_="2", title="Savanna", body="A zebra has stripes."))
    assert fuzzy.Settings().rerank is None
    assert _rows(run(c.graph_router.query(text="animal stripes")))
    assert calls == []
    monkeypatch.setattr(fuzzy.SETTINGS, "rerank", rerank.DEFAULT)
    run(c.graph_router.query(text="animal stripes"))
    assert calls, "with the reranker switched on, find reads the passages with it"


def _counting_reranker(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    calls: list[int] = []

    def score(_question: str, passages: Sequence[str], _model: str = rerank.DEFAULT) -> list[float]:
        calls.append(len(passages))
        return [0.5] * len(passages)

    monkeypatch.setattr(rerank, "score", score)
    return calls


@pytest.mark.usefixtures("reranker_on")
def test_the_reranker_orders_the_related_tier(c: Components, monkeypatch: pytest.MonkeyPatch) -> None:
    def prefers_zebra(_question: str, passages: Sequence[str], _model: str = rerank.DEFAULT) -> list[float]:
        return [1.0 if "zebra" in p else 0.1 for p in passages]

    monkeypatch.setattr(rerank, "score", prefers_zebra)
    run(c.entity_router.create(type_="inbox", id_="1", title="Stripes", body="Stripes on a shirt, stripes on a flag."))
    run(c.entity_router.create(type_="inbox", id_="2", title="Savanna", body="A zebra has stripes."))
    page = run(c.graph_router.query(text="animal stripes"))
    related = [r for r, m in _rows(page) if m == "related"]
    assert related[0] == "inbox/2"


def test_a_row_shows_passages_with_the_section_read_opens_and_its_linked_entities(c: Components) -> None:
    run(c.entity_router.create(type_="project", id_="1", title="Checkout", body="Notes.\n"))
    body = "Intro.\n\n## Pool sizing\n\nThe connection pool holds twenty.\n"
    created = run(
        c.entity_router.create(type_="decision", fields=decider(c.entity_router), title="Twenty connections", parent="project/1", body=body)
    )
    row = run(c.graph_router.query(text="connection pool")).items[0]
    assert row.ref == created.ref
    assert row.passages
    assert row.passages[0].section == "pool-sizing"
    assert "twenty" in run(c.entity_router.read(ref=row.ref, section=row.passages[0].section)).body
    assert row.related
    assert (row.related[0].ref, row.related[0].type, row.related[0].edge, row.related[0].dir) == (
        "project/1",
        "project",
        "contained_in",
        "out",
    )


def test_a_neighbour_says_which_way_its_edge_points(c: Components) -> None:
    run(c.entity_router.create(type_="project", id_="1", title="Checkout pool", body="The connection pool project."))
    run(
        c.entity_router.create(
            type_="decision",
            fields=decider(c.entity_router),
            title="Twenty connections",
            parent="project/1",
            body="The connection pool holds twenty.",
        )
    )
    rows = {row.ref: row for row in run(c.graph_router.query(text="connection pool")).items}
    project = rows["project/1"]
    assert project.related
    assert [(n.type, n.edge, n.dir) for n in project.related] == [("decision", "contained_in", "in")]


def test_a_second_passage_only_from_another_section_and_no_passage_runs_long(c: Components) -> None:
    filler = " ".join(["The connection pool holds twenty and the pool grows on demand."] * 30)
    run(c.entity_router.create(type_="inbox", id_="1", title="Pools", body=f"## Sizing\n\n{filler}\n"))
    two = f"## Sizing\n\nThe connection pool holds twenty.\n\n## Growth\n\n{filler}\n"
    run(c.entity_router.create(type_="inbox", id_="2", title="Pool growth", body=two))
    rows = {row.ref: row for row in run(c.graph_router.query(text="connection pool")).items}
    one_section = rows["inbox/1"].passages or []
    assert [p.section for p in one_section] == ["sizing"]  # several chunks, one section: one passage
    sections = [p.section for p in rows["inbox/2"].passages or []]
    assert len(sections) == len(set(sections))
    assert all(len(p.text) <= PASSAGE_CHARS for row in rows.values() for p in row.passages or [])


def test_a_one_word_lookup_that_matches_is_not_padded(c: Components) -> None:
    run(c.entity_router.create(type_="inbox", id_="1", title="Kickoff", body="Fabrikam joined the call."))
    run(c.entity_router.create(type_="inbox", id_="2", title="Unrelated", body="A call about the garden."))
    page = run(c.graph_router.query(text="Fabrikam"))
    assert _rows(page) == [("inbox/1", "text")]


@pytest.mark.usefixtures("reranker_on")
def test_another_verb_completes_while_the_reranker_runs(c: Components, monkeypatch: pytest.MonkeyPatch) -> None:
    started, release = threading.Event(), threading.Event()

    def slow(_question: str, passages: Sequence[str], _model: str = rerank.DEFAULT) -> list[float]:
        started.set()
        assert release.wait(timeout=30), "the reranker was never released: it ran on the event loop"
        return [0.5] * len(passages)

    monkeypatch.setattr(rerank, "score", slow)
    run(c.entity_router.create(type_="inbox", id_="1", title="Pool sizing", body="The connection pool holds twenty."))
    run(c.entity_router.create(type_="inbox", id_="2", title="Swimming pool rota", body="Who cleans the pool on Fridays."))

    async def _both() -> tuple[Any, Any]:
        find = asyncio.create_task(c.graph_router.query(text="connection pool"))
        assert await asyncio.to_thread(started.wait, 30)
        other = await c.entity_router.read(ref="inbox/2")  # the loop is free while the model runs
        release.set()
        return other, await find

    other, page = run(_both())
    assert other.title == "Swimming pool rota"
    assert ("inbox/2", "related") in _rows(page)


def test_a_passage_leaves_out_the_heading_its_section_already_names(c: Components) -> None:
    run(c.entity_router.create(type_="inbox", id_="1", title="Pool sizing", body="# Pool sizing\n\nThe connection pool holds twenty."))
    row = run(c.graph_router.query(text="connection pool")).items[0]
    assert row.passages
    assert row.passages[0].text == "The connection pool holds twenty."


def test_only_the_first_rows_name_their_linked_entities(c: Components) -> None:
    run(c.entity_router.create(type_="person", id_="1", title="Robin Vale"))
    for i in range(1, NEIGHBOUR_ROWS + 3):
        body = "The connection pool, said [[person/1|Robin]]."
        run(c.entity_router.create(type_="inbox", id_=str(i), title=f"Pool note {i}", body=body))
    rows = run(c.graph_router.query(text="connection pool", type_="inbox", limit=NEIGHBOUR_ROWS + 2)).items
    assert len(rows) == NEIGHBOUR_ROWS + 2
    assert all(row.related for row in rows[:NEIGHBOUR_ROWS])
    assert not any(row.related for row in rows[NEIGHBOUR_ROWS:])


@pytest.mark.usefixtures("reranker_on")
def test_a_find_while_the_reranker_warms_keeps_the_fused_order_rather_than_wait(c: Components, monkeypatch: pytest.MonkeyPatch) -> None:
    def never(_question: str, _passages: Sequence[str], _model: str = rerank.DEFAULT) -> list[float]:
        msg = "a find must not wait on a reranker the warm service is still loading"
        raise AssertionError(msg)

    monkeypatch.setattr(rerank, "score", never)
    run(c.entity_router.create(type_="inbox", id_="1", title="Pool sizing", body="The connection pool holds twenty."))
    run(c.entity_router.create(type_="inbox", id_="2", title="Swimming pool rota", body="Who cleans the pool on Fridays."))
    rerank.expect()
    page = run(c.graph_router.query(text="connection pool"))
    assert ("inbox/2", "related") in _rows(page)


@pytest.mark.usefixtures("reranker_on")
def test_once_warmed_the_reranker_orders_the_related_tier_again(c: Components, monkeypatch: pytest.MonkeyPatch) -> None:
    def prefers_zebra(_question: str, passages: Sequence[str], _model: str = rerank.DEFAULT) -> list[float]:
        return [1.0 if "zebra" in p else 0.1 for p in passages]

    monkeypatch.setattr(rerank, "score", prefers_zebra)
    run(c.entity_router.create(type_="inbox", id_="1", title="Stripes", body="Stripes on a shirt, stripes on a flag."))
    run(c.entity_router.create(type_="inbox", id_="2", title="Savanna", body="A zebra has stripes."))
    rerank.expect()
    rerank.warm()
    related = [r for r, m in _rows(run(c.graph_router.query(text="animal stripes"))) if m == "related"]
    assert related[0] == "inbox/2"


def test_a_failed_warm_up_hands_the_load_back_to_find(monkeypatch: pytest.MonkeyPatch) -> None:
    from a2kay.core.typed_errors import SearchAssetMissingError  # noqa: PLC0415

    def missing(_model: str = rerank.DEFAULT) -> None:
        msg = "no reranker"
        raise SearchAssetMissingError(msg, details={"asset": "rerank_model"})

    monkeypatch.setattr(rerank, "load", missing)
    rerank.expect()
    with pytest.raises(SearchAssetMissingError):
        rerank.warm()
    assert not rerank.warming()


def test_the_reranker_reads_every_passage_the_embedder_reads_whole() -> None:
    assert rerank.MODELS[rerank.DEFAULT].max_tokens >= embed.LONG_MAX_TOKENS


@pytest.mark.parametrize("limit", [1, 2, 3, 20])
@pytest.mark.parametrize("text", ["connection pool", "zzqx pool"])
def test_every_page_of_a_related_query_keeps_the_invariants(c: Components, text: str, limit: int) -> None:
    """Rows reach ``total + related``, the cursor is there exactly while rows remain, and the
    rows walked are the same, in the same order, whatever ``limit`` (result-aggregation audit
    R1, R2; find-one-ranking: a question's head is carried in the cursor)."""
    for i in range(1, 4):
        run(c.entity_router.create(type_="inbox", id_=str(i), title=f"Sizing {i}", body="The connection pool holds twenty."))
    for i in range(4, 6):
        run(c.entity_router.create(type_="inbox", id_=str(i), title=f"Rota {i}", body="Who cleans the pool on Fridays."))

    def walk(n: int) -> list[dict[str, Any]]:
        return walk_pages(lambda cursor: run(c.graph_router.query(text=text, limit=n, cursor=cursor)), limit=n)

    rows = walk(limit)
    exact = sorted(r["ref"] for r in rows if r.get("match") != "related")
    assert exact == (["inbox/1", "inbox/2", "inbox/3"] if text == "connection pool" else [])
    assert sorted(r["ref"] for r in rows) == [f"inbox/{i}" for i in range(1, 6)]
    assert [r["ref"] for r in rows] == [r["ref"] for r in walk(20)]
