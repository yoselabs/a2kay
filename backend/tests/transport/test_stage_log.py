"""The stage log's one rule: progress at a bounded rate, the last count always (ADR 0066)."""

from __future__ import annotations

import io
import logging
import os
import re
import threading
import time
from datetime import datetime
from typing import TYPE_CHECKING, override

import pytest

from a2kay.transport.readiness import Readiness
from a2kay.transport.stage_log import StageLog, log_stages

if TYPE_CHECKING:
    from pathlib import Path


def _untimed(text: str) -> str:
    return re.sub(r"^\S+ ", "", text, flags=re.MULTILINE)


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
    assert _untimed(stream.getvalue()) == "a2kay: refused: the vault is in format 99\n"


def test_a_root_handler_does_not_write_each_startup_line_a_second_time() -> None:
    root_lines = io.StringIO()
    root = logging.getLogger()
    root_handler = logging.StreamHandler(root_lines)
    root.addHandler(root_handler)  # what a library's basicConfig leaves behind
    stream = io.StringIO()
    undo = log_stages(Readiness(), stream)
    try:
        logging.getLogger("a2kay.startup").info("warm-up: embedder loading")
        undo()  # drains the listener: the line is written by the time this returns
        assert _untimed(stream.getvalue()) == "a2kay: warm-up: embedder loading\n"
        assert root_lines.getvalue() == ""
    finally:
        root.removeHandler(root_handler)
    assert logging.getLogger("a2kay.startup").propagate is True  # undone, so caplog sees it again


def test_every_line_carries_an_iso_timestamp_in_front_of_the_prefix() -> None:
    stream = io.StringIO()
    undo = log_stages(Readiness(), stream)
    try:
        logging.getLogger("a2kay.startup").info("warm-up: embedder loading")
    finally:
        undo()
    stamp, _, rest = stream.getvalue().partition(" ")
    assert rest == "a2kay: warm-up: embedder loading\n"
    assert datetime.fromisoformat(stamp).utcoffset() is not None  # ISO 8601 with its offset


def test_a_line_is_written_by_the_listener_thread_never_by_the_caller() -> None:
    """The loop only enqueues (a2kay-6x01.48): a stream that blocks, or a flush held behind another thread's
    library load, must not stall the thread that logged."""
    writers: list[str] = []

    class Recording(io.StringIO):
        @override
        def write(self, text: str, /) -> int:
            writers.append(threading.current_thread().name)
            return super().write(text)

    undo = log_stages(Readiness(), Recording())
    try:
        logging.getLogger("a2kay.startup").info("warm-up: embedder loading")
    finally:
        undo()
    assert writers
    assert threading.current_thread().name not in writers


def test_undoing_drains_every_line_in_the_order_it_was_logged() -> None:
    """The queue loses nothing at shutdown and reorders nothing, however many lines are still waiting when it is undone."""
    stream = io.StringIO()
    undo = log_stages(Readiness(), stream)
    logger = logging.getLogger("a2kay.startup")
    try:
        for n in range(500):
            logger.info("line %d", n)
        try:
            raise RuntimeError("boom")  # noqa: EM101 — a logged failure keeps its traceback through the queue
        except RuntimeError:
            logger.exception("failed")
    finally:
        undo()
    text = stream.getvalue()
    assert [line.split("a2kay: ")[1] for line in text.splitlines()[:500]] == [f"line {n}" for n in range(500)]
    assert "failed\nTraceback" in text
    assert text.rstrip().endswith("RuntimeError: boom")


def test_log_stages_writes_the_file_beside_the_stream_and_rolls_it_daily_keeping_thirty_days(tmp_path: Path) -> None:
    """The log file is the server's own: a day-old file rolls to a dated name on the next line, and the 31st-oldest is dropped."""
    log = tmp_path / "daemon.log"
    log.write_text("yesterday's line\n")
    two_days_ago = time.time() - 2 * 86400
    os.utime(log, (two_days_ago, two_days_ago))
    for day in range(1, 36):
        (tmp_path / f"daemon.log.2026-09-{day:02d}").write_text("old\n")
    stream = io.StringIO()
    undo = log_stages(Readiness(), stream, log_file=log)
    try:
        logging.getLogger("a2kay.startup").info("warm-up: embedder loading")
    finally:
        undo()
    assert _untimed(stream.getvalue()) == "a2kay: warm-up: embedder loading\n"  # stdout still gets it
    assert _untimed(log.read_text()) == "a2kay: warm-up: embedder loading\n"  # the new day's file holds only the new line
    rolled = sorted(path.name for path in tmp_path.glob("daemon.log.*"))
    assert len(rolled) == 30
    assert any(path.read_text() == "yesterday's line\n" for path in tmp_path.glob("daemon.log.*"))
