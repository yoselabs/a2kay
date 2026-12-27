from __future__ import annotations

import asyncio
import sqlite3
import threading
from typing import TYPE_CHECKING

import pytest

from a2kay.services.search import embed, rerank
from a2kay.services.search import warm as search_warm
from a2kay.services.search.find_gate import FindGate
from a2kay.services.search.warm import make_search_warm_service
from tests._helpers import run
from tests.services.search._warm_support import components, fake_documents, fake_vector, poll

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components
    from a2kay.services.search.index.vectors import Coverage

from tests.services.search.cold_start._helpers import _create, _drive_until


def test_the_background_pass_defaults_to_small_batches_and_half_the_cores(monkeypatch: pytest.MonkeyPatch) -> None:
    assert search_warm.BACKGROUND_BATCH == 2
    for cpus, threads in ((1, 1), (2, 1), (8, 4), (9, 4)):
        monkeypatch.setattr(embed, "available_cpus", lambda cpus=cpus: cpus)
        assert embed.embed_threads() == threads
    monkeypatch.setattr(embed, "available_cpus", lambda: 1)
    assert embed.embed_threads() == 1


def test_the_embedder_loads_with_its_threads_capped(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[dict[str, object]] = []
    fake = type("Llama", (), {"__init__": lambda _self, **kw: seen.append(kw)})
    monkeypatch.setattr("llama_cpp.Llama", fake)
    monkeypatch.setattr(embed, "available_cpus", lambda: 8)
    embed._llama(model_path="m", embedding=True)
    embed._llama(model_path="m", vocab_only=True)
    assert (seen[0]["n_threads"], seen[0]["n_threads_batch"]) == (4, 4)  # both: n_threads_batch would take every core
    assert "n_threads" not in seen[1]  # a vocabulary-only load computes nothing


def test_the_find_gate_waits_out_a_running_find_and_the_grace_after_it() -> None:
    now = [100.0]
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)
        now[0] += seconds

    gate = FindGate(clock=lambda: now[0], sleep=sleep)

    async def _drive() -> None:
        await gate.quiet(2.0)  # never a find: no wait at all
        assert slept == []
        with gate.running():
            with gate.running():  # two finds at once
                assert gate.active == 2
            waiting = asyncio.create_task(gate.quiet(2.0))
            for _ in range(5):
                await asyncio.sleep(0)
            assert not waiting.done()  # one is still running
        await waiting
        assert slept == [2.0]  # the grace, counted from when the last one ended
        assert gate.active == 0

    run(_drive())


def _three_pending(tmp_path: Path) -> Components:
    c = components(tmp_path)
    for i in range(3):
        _create(c, str(i + 1), f"quorvex body {i}")
    run(c.retrieval.ensure_search(c.write_scope.guard))
    assert c.search.pending(100)
    return c


@pytest.mark.usefixtures("fake_model")
def test_a_find_that_starts_mid_pass_holds_back_the_next_batch_until_it_ends(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = _three_pending(tmp_path)
    batches: list[int] = []
    in_flight, release, second = threading.Event(), threading.Event(), threading.Event()

    def documents(texts: list[str]) -> list[list[float]]:
        batches.append(len(texts))
        if len(batches) == 1:
            in_flight.set()
            assert release.wait(30)  # the first batch stays in flight until the find has started
        else:
            second.set()
        return fake_documents(texts)

    monkeypatch.setattr(embed, "embed_documents", documents)
    waiting = len(c.search.pending(100))

    async def _drive() -> None:
        task = asyncio.create_task(make_search_warm_service(c, settle=0.0, tick=0.01, grace=0.0)(None))
        try:
            assert await asyncio.to_thread(in_flight.wait, 30)
            with c.retrieval.finds.running():  # a find starts while batch 1 is in flight
                release.set()  # the batch in flight finishes, and the pass comes back for the next one
                await poll(lambda: len(c.search.pending(100)) == waiting - 2)  # batch 1's two chunks are stored
                # The negative side: a window in which the next batch would have started were nothing holding it back.
                assert not await asyncio.to_thread(second.wait, 0.5)
                assert batches == [2]
            assert await asyncio.to_thread(second.wait, 30)  # the find is over: the pass goes on
            await poll(lambda: not c.search.pending(1))
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    run(_drive())
    assert not c.search.pending(1)
    assert max(batches) <= search_warm.BACKGROUND_BATCH  # the rest follow, small


@pytest.mark.usefixtures("fake_model")
def test_a_real_find_runs_inside_the_gate_and_says_semantic_partial_while_chunks_are_pending(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = _three_pending(tmp_path)
    run(search_warm.embed_batch(c.search, c.write_scope))  # one batch in: some chunks have vectors, some still wait
    during: list[int] = []

    def query(text: str) -> list[float]:
        during.append(c.retrieval.finds.active)  # the find's own query embedding runs inside the gate
        return fake_vector(text)

    monkeypatch.setattr(embed, "embed_query", query)
    page = run(c.graph_router.query(text="quorvex"))
    assert page.semantic == "partial"
    assert during
    assert set(during) == {1}
    assert c.retrieval.finds.active == 0  # and the gate is open again when the find is over


class _BrokenCounts:
    """The failures a count can meet between batches: the store closed under it, or its table dropped by a rebuild."""

    def __init__(self, error: Exception) -> None:
        self.error = error

    def __call__(self, *_args: object) -> object:
        raise self.error


_COUNT_ERRORS = [sqlite3.ProgrammingError("Cannot operate on a closed database."), sqlite3.OperationalError("no such table: search_chunks")]


@pytest.mark.parametrize("error", _COUNT_ERRORS, ids=["closed", "dropped"])
def test_a_coverage_count_that_fails_does_not_end_the_warm_service_and_the_pass_goes_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    c = components(tmp_path)
    monkeypatch.setattr(embed, "embed_documents", fake_documents)
    monkeypatch.setattr(rerank, "load", lambda _model=rerank.DEFAULT: None)
    c.search.build(c.layout.vault_root, c.ontology.schemas)
    monkeypatch.setattr(c.search, "coverage", _BrokenCounts(error))
    monkeypatch.setattr(c.search, "skipped_unembedded", _BrokenCounts(error))
    search_warm.reset_state()

    _drive_until(make_search_warm_service(c, settle=0.0, tick=0.01), lambda: not c.search.pending(1))

    assert not c.search.pending(1)  # every chunk embedded although no count ever succeeded
    shown = search_warm.status([])["coverage"]
    assert shown["percent"] == 0  # type: ignore[index] — never 100 before a count has been taken


def test_health_always_carries_coverage_in_one_shape_zeroed_until_the_first_count(tmp_path: Path) -> None:
    search_warm.reset_state()
    before = search_warm.status([])["coverage"]
    assert set(before) == set(search_warm.COVERAGE_KEYS)  # type: ignore[arg-type]
    assert (before["total"], before["percent"], before["pass"]) == (0, 0, "waiting")  # type: ignore[index]

    c = components(tmp_path)
    c.search.build(c.layout.vault_root, c.ontology.schemas)
    run(search_warm._pass.refresh(c.search))
    after = search_warm.status([])["coverage"]
    assert set(after) == set(search_warm.COVERAGE_KEYS)  # type: ignore[arg-type]
    assert after["total"] > 0  # type: ignore[index,operator]
    assert after["percent"] == 0  # type: ignore[index]

    search_warm.reset_state()
    assert search_warm.status([])["coverage"] == before


def test_an_idle_pass_counts_at_most_once_a_minute_and_a_pass_with_work_counts_every_batch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = components(tmp_path)
    c.search.build(c.layout.vault_root, c.ontology.schemas)
    counts: list[int] = []
    real = c.search.coverage

    def counted(skipped: int | None = None) -> Coverage:
        counts.append(1)
        return real(skipped)

    monkeypatch.setattr(c.search, "coverage", counted)
    search_warm.reset_state()

    run(search_warm._pass.refresh(c.search))
    run(search_warm._pass.refresh_if_due(c.search, done=0))  # idle, a moment later: no count
    assert len(counts) == 1
    run(search_warm._pass.refresh_if_due(c.search, done=2))  # a batch ran: counted
    assert len(counts) == 2
