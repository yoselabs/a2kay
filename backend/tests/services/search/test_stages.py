"""A find's stage timings (services/search/stages.py): one log line says where the time went (a2kay-6x01.56)."""

from __future__ import annotations

import asyncio
import itertools
import logging
import re
from typing import TYPE_CHECKING

import pytest

from a2kay.services.search import fuzzy, stages
from tests._helpers import run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components

_EVERY_KEY = [
    "embed_ms",
    "fts_ms",
    "vector_ms",
    "fuse_ms",
    "graph_ms",
    "rerank1_docs",
    "rerank1_ms",
    "rerank2_docs",
    "rerank2_ms",
    "enrich_ms",
    "other_ms",
    "total_ms",
]


def _fields(line: str) -> dict[str, int]:
    return {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", line)}


def _stage_sum(fields: dict[str, int]) -> int:
    return sum(v for k, v in fields.items() if k.endswith("_ms") and k != "total_ms")


class _Ticks:
    """A clock that moves 10 ms on each read, so every span lasts exactly one tick."""

    def __init__(self) -> None:
        self._n = itertools.count()

    def __call__(self) -> float:
        return next(self._n) * 0.010


def test_the_line_carries_every_stage_and_the_stages_and_the_remainder_sum_to_the_total() -> None:
    found = stages.FindStages(_Ticks())
    with found.span("embed"):
        pass
    with found.span("rerank2", docs=12):
        pass
    with found.span("rerank2", docs=3):
        pass
    fields = _fields(found.line())
    assert list(fields) == _EVERY_KEY
    got = (fields["embed_ms"], fields["rerank2_ms"], fields["rerank2_docs"], fields["fts_ms"], fields["rerank1_docs"])
    assert got == (10, 20, 15, 0, 0)
    assert fields["other_ms"] == 40  # the ticks the clock moved between the spans
    assert _stage_sum(fields) == fields["total_ms"]


def test_outside_a_recording_a_stage_is_a_no_op(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="a2kay.startup"), stages.stage("fts"):
        pass
    assert caplog.messages == []


@pytest.fixture
def c(tmp_path: Path) -> Components:
    return init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", plugin="numbered")


def test_a_text_find_logs_one_line_with_every_stage_and_the_rerank_sizes(
    c: Components, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    for i in range(1, 16):
        run(c.entity_router.create(type_="inbox", id_=str(i), title=f"Pool note {i}", body=f"The connection pool holds {i} handles."))
    monkeypatch.setattr(stages, "CLOCK", _Ticks())
    monkeypatch.setattr(fuzzy.SETTINGS, "rerank_depth", 15)
    with caplog.at_level(logging.DEBUG, logger="a2kay.startup"):
        run(c.graph_router.query(text="connection pool handles"))
    lines = [m for m in caplog.messages if m.startswith("find: stages ")]
    assert len(lines) == 1
    fields = _fields(lines[0])
    assert list(fields) == _EVERY_KEY
    assert fields["rerank1_docs"] == 15
    assert fields["rerank2_docs"] == fuzzy.SETTINGS.rerank_keep
    assert fields["fts_ms"] > 0
    assert fields["enrich_ms"] > 0
    assert _stage_sum(fields) == fields["total_ms"]


def test_a_list_find_and_each_question_of_a_batch_log_their_own_line(c: Components, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG, logger="a2kay.startup"):
        run(c.graph_router.query(type_="inbox"))
        run(c.graph_router.query(queries=[{"text": "alpha beta"}, {"text": "gamma delta"}]))
    assert sum(m.startswith("find: stages ") for m in caplog.messages) == 3


def test_two_finds_at_once_keep_their_own_stage_numbers_even_across_a_worker_thread(caplog: pytest.LogCaptureFixture) -> None:
    both_in = [asyncio.Event(), asyncio.Event()]

    async def find(me: int, docs: int) -> None:
        with stages.recording():
            both_in[me].set()
            await asyncio.gather(*(e.wait() for e in both_in))  # each is inside its recording while the other charges
            await asyncio.to_thread(_charge, docs)

    def _charge(docs: int) -> None:
        with stages.stage("rerank1", docs):
            pass

    async def both() -> None:
        await asyncio.gather(find(0, 3), find(1, 5))

    with caplog.at_level(logging.DEBUG, logger="a2kay.startup"):
        run(both())
    docs = sorted(_fields(m)["rerank1_docs"] for m in caplog.messages if m.startswith("find: stages "))
    assert docs == [3, 5]


def test_a_stage_that_raises_still_logs_the_line_and_the_error_goes_on(caplog: pytest.LogCaptureFixture) -> None:
    def refused() -> None:
        with stages.recording(), stages.stage("fts"):
            msg = "refused"
            raise ValueError(msg)

    with caplog.at_level(logging.DEBUG, logger="a2kay.startup"), pytest.raises(ValueError, match="refused"):
        refused()
    assert len([m for m in caplog.messages if m.startswith("find: stages ")]) == 1


@pytest.mark.parametrize(
    ("step_s", "level"),
    [
        pytest.param(0.010, logging.DEBUG, id="a_quick_find_is_a_debug_line"),
        pytest.param(stages.SLOW_FIND_MS / 1000, logging.INFO, id="a_slow_find_stays_an_info_line"),
    ],
)
def test_a_find_logs_its_line_at_info_only_when_slow(
    step_s: float, level: int, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    # a2kay-x7xr: one INFO line per query was most of daemon.log; the line stays at INFO where it matters, on a slow find.
    reads = itertools.count()
    monkeypatch.setattr(stages, "CLOCK", lambda: next(reads) * step_s)
    with caplog.at_level(logging.DEBUG, logger="a2kay.startup"), stages.recording():
        pass
    assert [r.levelno for r in caplog.records if r.getMessage().startswith("find: stages ")] == [level]
