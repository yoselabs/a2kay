"""Keep-warm: an idle server touches what a find reads (a2kay-6x01.56), on a cadence a find within it defers.

Every test replaces the embedder (the autouse ``no_model`` refuses it; ``fake_model`` stands in for it), so a touch that
loaded the real model would fail here.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from typing import TYPE_CHECKING

import pytest

from a2kay.services.search import embed, rerank
from a2kay.services.search import warm as search_warm
from a2kay.services.search.find_gate import FindGate
from a2kay.services.search.warm import make_search_warm_service
from tests._helpers import run
from tests.services.search._warm_support import components, fake_documents, fake_vector, poll, refuse_model

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Collection, Coroutine
    from pathlib import Path

    from a2kay.app import Components
    from a2kay.core.sensitivity import Visibility


@pytest.fixture(autouse=True)
def no_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(embed, "embed_documents", refuse_model)
    monkeypatch.setattr(embed, "embed_query", refuse_model)


@pytest.fixture
def fake_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(embed, "embed_documents", fake_documents)
    monkeypatch.setattr(embed, "embed_query", fake_vector)


# 9 keep-warm: an idle server touches what a find reads (a2kay-6x01.56) ---------


class _Clock:
    """A clock the test moves by hand."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class _Touches:
    """Every call a keep-warm touch makes: the embedder, each reranker, the vector scan, the keyword read."""

    def __init__(self, c: Components, monkeypatch: pytest.MonkeyPatch) -> None:
        self.calls: list[object] = []

        def query(text: str) -> list[float]:
            self.calls.append("embed")
            return fake_vector(text)

        def score(_question: str, passages: list[str], model: str = rerank.DEFAULT) -> list[float]:
            self.calls.append((model, len(passages)))
            return [0.5] * len(passages)

        real_vec, real_lex = c.search.vec, c.search.lex

        def vec(
            qemb: list[float],
            n: int,
            *,
            visibility: Visibility,
            kinds: Collection[str] | None = None,
            within: Collection[str] | None = None,
        ) -> list[tuple[int, float]]:
            self.calls.append("vec")
            return real_vec(qemb, n, visibility=visibility, kinds=kinds, within=within)

        def lex(
            query: str, n: int, *, visibility: Visibility, kinds: Collection[str] | None = None, within: Collection[str] | None = None
        ) -> list[tuple[int, float]]:
            self.calls.append("lex")
            return real_lex(query, n, visibility=visibility, kinds=kinds, within=within)

        monkeypatch.setattr(embed, "warm_query", query)
        monkeypatch.setattr(rerank, "score", score)
        monkeypatch.setattr(c.search, "vec", vec)
        monkeypatch.setattr(c.search, "lex", lex)


def _idle_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, keep_warm: float
) -> tuple[Components, _Clock, _Touches, Callable[[object], Coroutine[object, object, None]]]:
    c = components(tmp_path)
    clock = _Clock()
    c.retrieval.finds = FindGate(clock=clock)
    touches = _Touches(c, monkeypatch)
    service = make_search_warm_service(c, settle=0.0, tick=0.01, clock=clock, keep_warm=keep_warm)
    return c, clock, touches, service


async def _ticks(n: int = 15) -> None:
    for _ in range(n):
        await asyncio.sleep(0.01)


async def _until(done: Callable[[], bool]) -> None:
    await poll(done)
    if done():
        return
    msg = "the condition never held"
    raise AssertionError(msg)


async def _until_warm(c: Components) -> None:
    await _until(lambda: search_warm.status([])["embedder"] == "ready" and not c.search.pending(1))


@pytest.mark.usefixtures("fake_model")
def test_an_idle_server_touches_its_models_and_index_once_the_cadence_has_passed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c, clock, touches, service = _idle_server(tmp_path, monkeypatch, keep_warm=120.0)

    async def _drive() -> None:
        task = asyncio.create_task(service(None))
        try:
            await _until_warm(c)
            touches.calls.clear()
            clock.now += 119
            await _ticks()
            assert touches.calls == []  # not yet: the warm-up itself just did all of this
            clock.now += 2
            await _until(lambda: "lex" in touches.calls)
            await _ticks()
            assert touches.calls == ["embed", ("mmarco-mminilm", 1), (rerank.DEFAULT, 1), "vec", "lex"]
            clock.now += 10
            await _ticks()
            assert touches.calls.count("embed") == 1  # one touch per cadence, not one per tick
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    run(_drive())


@pytest.mark.usefixtures("fake_model")
def test_a_find_within_the_cadence_defers_the_touch_and_one_running_blocks_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c, clock, touches, service = _idle_server(tmp_path, monkeypatch, keep_warm=120.0)

    async def _drive() -> None:
        task = asyncio.create_task(service(None))
        try:
            await _until_warm(c)
            touches.calls.clear()
            clock.now += 100
            with c.retrieval.finds.running():
                clock.now += 30  # a find is running at the cadence
                await _ticks()
            assert touches.calls == []
            clock.now += 50  # the find ended 50 s ago
            await _ticks()
            assert touches.calls == []
            clock.now += 80  # 130 s of quiet
            await _until(lambda: "lex" in touches.calls)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    run(_drive())


@pytest.mark.usefixtures("fake_model")
def test_a_failed_touch_ends_nothing_and_is_tried_again_next_cadence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c, clock, touches, service = _idle_server(tmp_path, monkeypatch, keep_warm=60.0)

    def broken(_text: str) -> list[float]:
        touches.calls.append("embed")
        msg = "the model went away"
        raise RuntimeError(msg)

    monkeypatch.setattr(embed, "warm_query", broken)

    async def _drive() -> None:
        task = asyncio.create_task(service(None))
        try:
            await _until_warm(c)
            touches.calls.clear()
            for round_ in (1, 2):
                clock.now += 61
                await _until(lambda n=round_: touches.calls.count("embed") >= n)
            assert not task.done()
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    run(_drive())


async def _idle_for_a_cadence(c: Components, clock: _Clock, touches: _Touches, *, seconds: float = 130.0) -> None:
    await _until_warm(c)
    touches.calls.clear()  # the warm-up's own calls
    clock.now += seconds
    await _ticks()


def _drive_one(service: Callable[[object], Coroutine[object, object, None]], scenario: Callable[[], Awaitable[None]]) -> None:
    async def _drive() -> None:
        task = asyncio.create_task(service(None))
        try:
            await scenario()
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    run(_drive())


def test_a_touch_waits_for_the_embedder_to_be_ready(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The autouse ``no_model`` makes the embedder fail, so the pass never calls it ready; the index reads as embedded."""
    c, clock, touches, service = _idle_server(tmp_path, monkeypatch, keep_warm=120.0)
    monkeypatch.setattr(c.search, "semantic", lambda: None)

    async def scenario() -> None:
        await _until(lambda: search_warm.status([])["embedder"] == "failed")
        touches.calls.clear()  # the warm-up's own calls
        clock.now += 500
        await _ticks()
        assert touches.calls == []

    _drive_one(service, scenario)


@pytest.mark.usefixtures("fake_model")
def test_a_touch_waits_for_a_chunk_to_be_embedded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c, clock, touches, service = _idle_server(tmp_path, monkeypatch, keep_warm=120.0)
    monkeypatch.setattr(c.search, "semantic", lambda: "off")

    async def scenario() -> None:
        await _idle_for_a_cadence(c, clock, touches)
        assert touches.calls == []

    _drive_one(service, scenario)


@pytest.mark.usefixtures("fake_model")
def test_a_reranker_whose_warm_up_failed_is_not_scored_by_a_touch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c, clock, touches, service = _idle_server(tmp_path, monkeypatch, keep_warm=120.0)

    async def scenario() -> None:
        await _until_warm(c)
        monkeypatch.setattr(rerank, "_failed", {rerank.DEFAULT})
        touches.calls.clear()
        clock.now += 130
        await _until(lambda: "lex" in touches.calls)
        assert ("mmarco-mminilm", 1) in touches.calls
        assert all(call != (rerank.DEFAULT, 1) for call in touches.calls)

    _drive_one(service, scenario)


@pytest.mark.usefixtures("fake_model")
def test_a_failing_touch_logs_once_per_streak_and_again_after_a_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    c, clock, touches, service = _idle_server(tmp_path, monkeypatch, keep_warm=60.0)
    working = embed.warm_query

    def broken(_text: str) -> list[float]:
        touches.calls.append("embed")
        msg = "the model went away"
        raise RuntimeError(msg)

    def failures() -> int:
        return sum("idle keep-warm failed" in m for m in caplog.messages)

    async def cadence(expect_embeds: int) -> None:
        clock.now += 61
        await _until(lambda: touches.calls.count("embed") >= expect_embeds)
        await _ticks()

    async def scenario() -> None:
        await _until_warm(c)
        touches.calls.clear()
        monkeypatch.setattr(embed, "warm_query", broken)
        await cadence(1)
        await cadence(2)
        assert failures() == 1  # two in a row: one line
        monkeypatch.setattr(embed, "warm_query", working)
        await cadence(3)  # a success ends the streak (the spy records the embed)
        monkeypatch.setattr(embed, "warm_query", broken)
        await cadence(4)
        assert failures() == 2

    with caplog.at_level(logging.INFO, logger="a2kay.startup"):
        _drive_one(service, scenario)


@pytest.mark.usefixtures("fake_model")
def test_a_touch_that_finds_the_index_closed_logs_one_short_line_and_no_traceback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    c, clock, _touches, service = _idle_server(tmp_path, monkeypatch, keep_warm=60.0)

    def closed() -> None:
        msg = "Cannot operate on a closed database."
        raise sqlite3.ProgrammingError(msg)

    async def scenario() -> None:
        await _until_warm(c)
        monkeypatch.setattr(c.search, "semantic", closed)
        for _ in range(3):
            clock.now += 61
            await _ticks()

    with caplog.at_level(logging.INFO, logger="a2kay.startup"):
        _drive_one(service, scenario)
    lines = [r for r in caplog.records if "keep-warm" in r.getMessage()]
    assert [r.getMessage() for r in lines] == ["warm-up: the idle keep-warm stopped, the index is closed"]
    assert lines[0].exc_info is None


@pytest.mark.parametrize(
    ("environ", "expected"),
    [
        ({}, search_warm.KEEP_WARM_EVERY),
        ({"A2KAY_KEEP_WARM": ""}, search_warm.KEEP_WARM_EVERY),
        ({"A2KAY_KEEP_WARM": "on"}, search_warm.KEEP_WARM_EVERY),
        ({"A2KAY_KEEP_WARM": "TRUE"}, search_warm.KEEP_WARM_EVERY),
        ({"A2KAY_KEEP_WARM": "off"}, None),
        ({"A2KAY_KEEP_WARM": " OFF "}, None),
        ({"A2KAY_KEEP_WARM": "false "}, None),
        ({"A2KAY_KEEP_WARM": "no"}, None),
        ({"A2KAY_KEEP_WARM": "0"}, None),
        ({"A2KAY_KEEP_WARM": "0.0"}, None),
        ({"A2KAY_KEEP_WARM": "300"}, 300.0),
        ({"A2KAY_KEEP_WARM": "10"}, 10.0),
        ({"A2KAY_KEEP_WARM": "3"}, search_warm.KEEP_WARM_FLOOR),
        ({"A2KAY_KEEP_WARM": "0.5"}, search_warm.KEEP_WARM_FLOOR),
    ],
)
def test_the_keep_warm_cadence_reads_the_environment_and_off_stops_it(
    environ: dict[str, str], expected: float | None, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING, logger="a2kay.startup"):
        assert search_warm.keep_warm_every(environ) == expected
    assert caplog.messages == []


@pytest.mark.parametrize("value", ["disabled", "none", "-5", "nan", "inf", "1m"])
def test_an_unrecognised_keep_warm_value_warns_once_and_uses_the_default(value: str, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger="a2kay.startup"):
        assert search_warm.keep_warm_every({"A2KAY_KEEP_WARM": value}) == search_warm.KEEP_WARM_EVERY
    assert len(caplog.messages) == 1
    assert "A2KAY_KEEP_WARM" in caplog.messages[0]
    assert repr(value) in caplog.messages[0]
