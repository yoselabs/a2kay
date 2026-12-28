from __future__ import annotations

import asyncio
import threading
from typing import TYPE_CHECKING

import pytest

from a2kay.services.search import fuzzy, rerank
from a2kay.services.search import settings as search_settings
from a2kay.services.search.retrieval.rows import NEIGHBOUR_ROWS, PASSAGE_CHARS
from tests._helpers import as_str, decider, run, walk_pages
from tests._vault import init_and_build

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from a2kay.app import Components
    from a2kay.wire.models import EntityRead, FindPage


@pytest.fixture
def c(tmp_path: Path) -> Components:
    return init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", plugin="numbered")


def _rows(page: FindPage) -> list[tuple[str, str | None]]:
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
    assert both.total == 0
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


def test_the_reranker_orders_the_related_tier(c: Components, monkeypatch: pytest.MonkeyPatch) -> None:
    def prefers_zebra(_question: str, passages: Sequence[str], _model: str = rerank.DEFAULT) -> list[float]:
        return [1.0 if "zebra" in p else 0.1 for p in passages]

    monkeypatch.setattr(rerank, "score", prefers_zebra)
    run(c.entity_router.create(type_="inbox", id_="1", title="Stripes", body="Stripes on a shirt, stripes on a flag."))
    run(c.entity_router.create(type_="inbox", id_="2", title="Savanna", body="A zebra has stripes."))
    page = run(c.graph_router.query(text="animal stripes"))
    related = [r for r, m in _rows(page) if m == "related"]
    assert related[0] == "inbox/2"


def test_a_row_shows_passages_with_the_section_read_opens_and_no_linked_entity_the_query_did_not_find(c: Components) -> None:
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
    assert row.related is None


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
    assert [p.section for p in one_section] == ["sizing"]
    sections = [p.section for p in rows["inbox/2"].passages or []]
    assert len(sections) == len(set(sections))
    assert all(len(p.text) <= PASSAGE_CHARS for row in rows.values() for p in row.passages or [])


def test_a_one_word_lookup_that_matches_is_not_padded(c: Components) -> None:
    run(c.entity_router.create(type_="inbox", id_="1", title="Kickoff", body="Fabrikam joined the call."))
    run(c.entity_router.create(type_="inbox", id_="2", title="Unrelated", body="A call about the garden."))
    page = run(c.graph_router.query(text="Fabrikam"))
    assert _rows(page) == [("inbox/1", "text")]


def test_another_verb_completes_while_the_reranker_runs(c: Components, monkeypatch: pytest.MonkeyPatch) -> None:
    started, release = threading.Event(), threading.Event()

    def slow(_question: str, passages: Sequence[str], _model: str = rerank.DEFAULT) -> list[float]:
        started.set()
        assert release.wait(timeout=30), "the reranker was never released: it ran on the event loop"
        return [0.5] * len(passages)

    monkeypatch.setattr(rerank, "score", slow)
    run(c.entity_router.create(type_="inbox", id_="1", title="Pool sizing", body="The connection pool holds twenty."))
    run(c.entity_router.create(type_="inbox", id_="2", title="Swimming pool rota", body="Who cleans the pool on Fridays."))

    async def _both() -> tuple[EntityRead, FindPage]:
        find = asyncio.create_task(c.graph_router.query(text="connection pool"))
        assert await asyncio.to_thread(started.wait, 30)
        other = await c.entity_router.read(ref="inbox/2")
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
    for i in range(1, NEIGHBOUR_ROWS + 3):
        body = "The connection pool." if i == 1 else "The connection pool, said [[inbox/1]]."
        run(c.entity_router.create(type_="inbox", id_=str(i), title=f"Pool note {i}", body=body))
    rows = run(c.graph_router.query(text="connection pool", type_="inbox", limit=NEIGHBOUR_ROWS + 2)).items
    assert len(rows) == NEIGHBOUR_ROWS + 2
    assert all(row.related for row in rows[:NEIGHBOUR_ROWS])
    assert not any(row.related for row in rows[NEIGHBOUR_ROWS:])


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
    assert page.rerank == "warming"
    assert page.model_dump()["rerank"] == "warming"
    assert run(c.graph_router.query(type_="inbox")).model_dump().get("rerank") is None


def test_once_warmed_the_reranker_orders_the_related_tier_again(c: Components, monkeypatch: pytest.MonkeyPatch) -> None:
    def prefers_zebra(_question: str, passages: Sequence[str], _model: str = rerank.DEFAULT) -> list[float]:
        return [1.0 if "zebra" in p else 0.1 for p in passages]

    monkeypatch.setattr(rerank, "score", prefers_zebra)
    run(c.entity_router.create(type_="inbox", id_="1", title="Stripes", body="Stripes on a shirt, stripes on a flag."))
    run(c.entity_router.create(type_="inbox", id_="2", title="Savanna", body="A zebra has stripes."))
    rerank.expect()
    rerank.warm()
    page = run(c.graph_router.query(text="animal stripes"))
    related = [r for r, m in _rows(page) if m == "related"]
    assert related[0] == "inbox/2"
    assert "rerank" not in page.model_dump()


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


def test_the_warm_up_state_is_off_warming_ready_or_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    both = ["mmarco-mminilm", rerank.DEFAULT]
    assert rerank.status([]) == {"state": "off", "models": []}
    assert rerank.status(both) == {"state": "warming", "models": both}
    rerank.warm("mmarco-mminilm")
    assert rerank.status(both)["state"] == "warming"
    rerank.warm(rerank.DEFAULT)
    assert rerank.status(both)["state"] == "ready"

    def missing(_model: str = rerank.DEFAULT) -> None:
        msg = "no reranker"
        raise RuntimeError(msg)

    monkeypatch.setattr(rerank, "load", missing)
    with pytest.raises(RuntimeError):
        rerank.warm(rerank.DEFAULT)
    assert rerank.status(both)["state"] == "failed"


def test_the_reranker_reads_a_passage_at_the_length_the_cascade_can_afford() -> None:
    assert rerank.MODELS[rerank.DEFAULT].max_tokens == 256
    assert rerank.MODELS["mmarco-mminilm"].max_tokens == 256


_WORDS = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot"]


class _Store:
    def headers(self, cids: Sequence[int]) -> dict[int, str]:
        return dict.fromkeys(cids, "")

    def chunk(self, cid: int) -> dict[str, str]:
        return {"body": _WORDS[cid]}


class _Scorers:
    def __init__(self, **tables: dict[str, float]) -> None:
        self.tables = tables
        self.calls: list[tuple[str, list[str]]] = []

    def __call__(self, _question: str, passages: Sequence[str], model: str = rerank.DEFAULT) -> list[float]:
        self.calls.append((model, list(passages)))
        return [self.tables[model].get(p, 0.0) for p in passages]


def _cascade(
    monkeypatch: pytest.MonkeyPatch,
    scorers: _Scorers,
    *,
    n: int = 6,
    keep: int = 2,
    answers: Sequence[str] = (),
    first: str | None = "mmarco-mminilm",
) -> list[str]:
    monkeypatch.setattr(rerank, "score", scorers)
    monkeypatch.setattr(fuzzy.SETTINGS, "rerank_first", first)
    monkeypatch.setattr(fuzzy.SETTINGS, "rerank_keep", keep)
    monkeypatch.setattr(fuzzy.SETTINGS, "rerank_depth", n)
    found = [fuzzy.Related(w, (i,), 0.0) for i, w in enumerate(_WORDS[:n])]
    out = fuzzy.rerank(_Store(), "which one", found, answers)  # pyrefly: ignore[bad-argument-type]
    return [r.key for r in out]


def test_the_first_stage_reads_every_candidate_and_the_main_reranker_only_the_best_few(monkeypatch: pytest.MonkeyPatch) -> None:
    scorers = _Scorers(
        **{"mmarco-mminilm": {"foxtrot": 0.9, "echo": 0.8, "charlie": 0.1}, rerank.DEFAULT: {"alpha": 0.2, "charlie": 0.7, "echo": 0.1}}
    )
    order = _cascade(monkeypatch, scorers)
    mixed = sorted(range(6), key=lambda i: -(fuzzy.rrf_score(i) + fuzzy.rrf_score({5: 0, 4: 1, 2: 2, 0: 3, 1: 4, 3: 5}[i])))
    kept, cut = [_WORDS[i] for i in mixed[:2]], [_WORDS[i] for i in mixed[2:]]
    assert [m for m, _ in scorers.calls] == ["mmarco-mminilm", rerank.DEFAULT]
    assert scorers.calls[0][1] == _WORDS
    assert sorted(scorers.calls[1][1]) == sorted(kept)
    assert order == sorted(kept, key=lambda w: -scorers.tables[rerank.DEFAULT].get(w, 0.0)) + cut
    assert set(kept) == {"alpha", "charlie"}
    assert order[:2] == ["charlie", "alpha"]


def test_the_graphs_answers_gain_the_boost_in_the_first_stage_too(monkeypatch: pytest.MonkeyPatch) -> None:
    table = {"mmarco-mminilm": dict.fromkeys(_WORDS[:4], 0.1), rerank.DEFAULT: {}}
    plain = _Scorers(**table)
    _ = _cascade(monkeypatch, plain, n=4, keep=2)
    assert "delta" not in plain.calls[1][1]
    boosted = _Scorers(**table)
    _ = _cascade(monkeypatch, boosted, n=4, keep=2, answers=["delta"])
    assert "delta" in boosted.calls[1][1]


def test_the_cascade_is_skipped_when_the_main_reranker_can_read_every_candidate(monkeypatch: pytest.MonkeyPatch) -> None:
    scorers = _Scorers(**{"mmarco-mminilm": {}, rerank.DEFAULT: {"charlie": 0.9, "alpha": 0.5}})
    order = _cascade(monkeypatch, scorers, n=4, keep=4)
    assert [m for m, _ in scorers.calls] == [rerank.DEFAULT]
    assert order[:2] == ["charlie", "alpha"]


def test_without_a_first_stage_bge_reads_every_candidate(monkeypatch: pytest.MonkeyPatch) -> None:
    scorers = _Scorers(**{"mmarco-mminilm": {}, rerank.DEFAULT: {"echo": 0.9, "bravo": 0.4}})
    order = _cascade(monkeypatch, scorers, first=None)
    assert [m for m, _ in scorers.calls] == [rerank.DEFAULT]
    assert scorers.calls[0][1] == _WORDS
    assert order[:2] == ["echo", "bravo"]


def test_equal_scores_keep_the_fused_order_through_both_stages(monkeypatch: pytest.MonkeyPatch) -> None:
    scorers = _Scorers(**{"mmarco-mminilm": {}, rerank.DEFAULT: {}})
    assert _cascade(monkeypatch, scorers, keep=3) == _WORDS
    assert scorers.calls[1][1] == _WORDS[:3]


def test_entities_past_the_depth_follow_the_cut_ones(monkeypatch: pytest.MonkeyPatch) -> None:
    scorers = _Scorers(**{"mmarco-mminilm": {"charlie": 0.9}, rerank.DEFAULT: {"charlie": 0.9}})
    monkeypatch.setattr(rerank, "score", scorers)
    monkeypatch.setattr(fuzzy.SETTINGS, "rerank_first", "mmarco-mminilm")
    monkeypatch.setattr(fuzzy.SETTINGS, "rerank_keep", 2)
    monkeypatch.setattr(fuzzy.SETTINGS, "rerank_depth", 3)
    found = [fuzzy.Related(w, (i,), 0.0) for i, w in enumerate(_WORDS[:5])]
    out = fuzzy.rerank(_Store(), "which one", found)  # pyrefly: ignore[bad-argument-type]
    keys = [r.key for r in out]
    assert keys[:2] == ["charlie", "alpha"]
    assert keys[2] == "bravo"
    assert keys[3:] == ["delta", "echo"]


@pytest.mark.parametrize("claimed", ["bge-reranker-v2-m3", "mmarco-mminilm"])
def test_a_find_keeps_the_fused_order_while_either_reranker_loads(monkeypatch: pytest.MonkeyPatch, claimed: str) -> None:
    scorers = _Scorers(**{"mmarco-mminilm": {"echo": 0.9}, rerank.DEFAULT: {"echo": 0.9}})
    rerank.expect(claimed)
    assert _cascade(monkeypatch, scorers) == _WORDS
    assert scorers.calls == []


def test_a_row_shows_one_passage_by_default() -> None:
    assert search_settings.Settings().passages == 1


@pytest.mark.parametrize("limit", [1, 2, 3, 20])
@pytest.mark.parametrize("text", ["connection pool", "zzqx pool"])
def test_every_page_of_a_related_query_keeps_the_invariants(c: Components, text: str, limit: int) -> None:
    for i in range(1, 4):
        run(c.entity_router.create(type_="inbox", id_=str(i), title=f"Sizing {i}", body="The connection pool holds twenty."))
    for i in range(4, 6):
        run(c.entity_router.create(type_="inbox", id_=str(i), title=f"Rota {i}", body="Who cleans the pool on Fridays."))

    def walk(n: int) -> list[dict[str, object]]:
        return walk_pages(lambda cursor: run(c.graph_router.query(text=text, limit=n, cursor=cursor)), limit=n)

    rows = walk(limit)
    exact = sorted(as_str(r["ref"]) for r in rows if r.get("match") != "related")
    assert exact == (["inbox/1", "inbox/2", "inbox/3"] if text == "connection pool" else [])
    assert sorted(as_str(r["ref"]) for r in rows) == [f"inbox/{i}" for i in range(1, 6)]
    assert [r["ref"] for r in rows] == [r["ref"] for r in walk(20)]


def _noise_and_answer(c: Components) -> None:
    run(c.entity_router.create(type_="inbox", id_="1", title="Stripes", body="Stripes on a shirt, stripes on a flag."))
    run(c.entity_router.create(type_="inbox", id_="2", title="Savanna", body="A zebra has stripes."))


def _zebra_only(_question: str, passages: Sequence[str], _model: str = rerank.DEFAULT) -> list[float]:
    return [0.9 if "zebra" in p else 0.0005 for p in passages]


def test_a_related_row_under_the_reranker_floor_is_kept_and_flagged_weak(c: Components, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rerank, "score", _zebra_only)
    _noise_and_answer(c)
    page = run(c.graph_router.query(text="animal stripes"))
    assert sorted(r for r, m in _rows(page) if m == "related") == ["inbox/1", "inbox/2"]
    by_ref = {r.ref: r.weak for r in page.items}
    assert by_ref == {"inbox/1": True, "inbox/2": None}
    assert page.related == 2
    assert page.weak == 1
    assert page.rerank is None


def test_a_weak_flag_survives_the_next_page(c: Components, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rerank, "score", _zebra_only)
    _noise_and_answer(c)
    first = run(c.graph_router.query(text="animal stripes", limit=1))
    second = run(c.graph_router.query(text="animal stripes", limit=1, cursor=first.next_cursor))
    assert [r.weak for r in (*first.items, *second.items)] == [None, True]


def test_the_flag_threshold_is_a_setting_and_none_flags_nothing(c: Components, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rerank, "score", _zebra_only)
    monkeypatch.setattr(fuzzy.SETTINGS, "related_floor", None)
    _noise_and_answer(c)
    page = run(c.graph_router.query(text="animal stripes"))
    assert sorted(r for r, m in _rows(page) if m == "related") == ["inbox/1", "inbox/2"]
    assert page.weak is None
    assert all(r.weak is None for r in page.items)


def test_the_floor_never_flags_a_text_match(c: Components, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rerank, "score", lambda _q, passages, _m=rerank.DEFAULT: [0.0001] * len(passages))
    _noise_and_answer(c)
    page = run(c.graph_router.query(text="zebra"))
    assert ("inbox/2", "text") in _rows(page)
    assert next(r for r in page.items if r.ref == "inbox/2").weak is None


def test_a_page_says_when_semantic_ranking_is_off(c: Components, monkeypatch: pytest.MonkeyPatch) -> None:
    _noise_and_answer(c)
    monkeypatch.setattr(fuzzy.SETTINGS, "rerank", None)
    assert run(c.graph_router.query(text="animal stripes")).rerank == "off"
