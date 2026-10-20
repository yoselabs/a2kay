"""The stage log's one rule: progress at a bounded rate, the last count always (ADR 0066)."""

from __future__ import annotations

import io
import logging

import pytest

from a2kay.transport.readiness import Readiness
from a2kay.transport.stage_log import StageLog, log_stages


@pytest.mark.parametrize(
    ("ticks", "logged"),
    [
        # (seconds after the stage began, done) for 10 files, one progress line every 5 s.
        ([(0.1, 1), (0.2, 2), (0.3, 10)], ["10 of 10"]),
        ([(1, 1), (5, 2), (6, 3), (9.9, 4), (10, 5), (11, 10)], ["2 of 10", "5 of 10", "10 of 10"]),
        ([(60, 1)], ["1 of 10"]),
    ],
    ids=["fast-stage-only-the-last", "one-line-per-interval", "a-slow-first-file"],
)
def test_progress_is_logged_at_a_bounded_rate_and_the_last_count_always(ticks: list[tuple[float, int]], logged: list[str]) -> None:
    now = [0.0]
    stream = io.StringIO()
    logger = logging.getLogger("tests.stage_log")
    handler = logging.StreamHandler(stream)
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    readiness = Readiness()
    unsubscribe = readiness.subscribe(StageLog(logger, interval=5.0, clock=lambda: now[0]))
    try:
        with readiness.stage("indexing", "building the search index"):
            for at, done in ticks:
                now[0] = at
                readiness.progress(done, 10)
    finally:
        unsubscribe()
        logger.removeHandler(handler)
    lines = stream.getvalue().splitlines()
    assert lines[0] == "indexing: building the search index"
    assert [line.removeprefix("indexing: ") for line in lines[1:-1]] == logged
    assert lines[-1].startswith("indexing: done in ")


def test_log_stages_writes_the_startup_to_its_stream_until_undone() -> None:
    stream = io.StringIO()
    readiness = Readiness()
    undo = log_stages(readiness, stream)
    readiness.refuse("the vault is in format 99")
    undo()
    readiness.ready()
    assert stream.getvalue() == "a2kay: refused: the vault is in format 99\n"
