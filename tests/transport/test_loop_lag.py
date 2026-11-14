"""The loop-lag watchdog: a stalled event loop is reported while it is stalled, with what ran (a2kay-6x01.48)."""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from typing import TYPE_CHECKING, override

import pytest

from a2kay.transport.loop_lag import DEFAULT_THRESHOLD, LoopLagWatchdog, lag_threshold

if TYPE_CHECKING:
    from collections.abc import Callable


class _Lines(logging.Handler):
    """Collects (monotonic time, level, message) of what the watchdog logs."""

    def __init__(self, on_stall: threading.Event | None = None) -> None:
        super().__init__()
        self._on_stall = on_stall
        self.records: list[tuple[float, int, str]] = []

    @override
    def emit(self, record: logging.LogRecord) -> None:
        self.records.append((time.monotonic(), record.levelno, record.getMessage()))
        if self._on_stall is not None and record.getMessage().startswith("loop stalled "):
            self._on_stall.set()

    def messages(self) -> list[str]:
        return [m for _, _, m in self.records]


def _watch(
    body: Callable[[], object],
    *,
    threshold: float = 0.15,
    stage: str = "tokenizers",
    on_stall: threading.Event | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> _Lines:
    lines = _Lines(on_stall)
    logger = logging.getLogger("tests.loop_lag")
    logger.addHandler(lines)
    logger.setLevel(logging.INFO)
    dog = LoopLagWatchdog(logger, stage=lambda: stage, threshold=threshold, interval=0.02, clock=clock)

    async def scenario() -> None:
        async with dog.watching():
            await asyncio.sleep(0.05)  # a few heartbeats before the body
            result = body()
            if asyncio.iscoroutine(result):
                await result
            await asyncio.sleep(0.1)  # the loop is back: the end line

    try:
        asyncio.run(scenario())
    finally:
        logger.removeHandler(lines)
    return lines


def _block_loop(seconds: float) -> None:
    time.sleep(seconds)


def test_a_blocked_loop_is_reported_while_it_is_still_blocked_with_stage_and_frames() -> None:
    blocked_until: list[float] = []

    def stall() -> None:
        _block_loop(0.5)
        blocked_until.append(time.monotonic())

    lines = _watch(stall)

    warnings = [(at, m) for at, level, m in lines.records if level == logging.WARNING]
    assert len(warnings) == 1  # one line for the whole stall, not one per poll
    at, message = warnings[0]
    assert at < blocked_until[0]  # logged by the watcher thread during the stall, not after
    assert message.startswith("loop stalled ")
    assert "(stage: tokenizers)" in message
    assert "_block_loop@test_loop_lag.py" in message  # the loop thread's hottest frame
    assert any(m.startswith("loop stall over after ") for m in lines.messages())  # the end, from the loop itself


def test_a_stall_caused_by_another_thread_names_that_thread_in_the_report() -> None:
    # Staged, not raced: the loop blocks until the watcher has logged, and the other thread stays in
    # its own frame for exactly that long, so no GIL or OS scheduling decides the outcome.
    release = threading.Event()
    in_frame = threading.Event()

    def _scan_the_vault() -> None:
        in_frame.set()
        while not release.is_set():
            time.sleep(0.005)  # innermost Python frame stays this function

    worker = threading.Thread(target=_scan_the_vault, name="vault-scan")

    def stall() -> None:
        worker.start()
        assert in_frame.wait(5)
        assert stalled.wait(5)  # the loop is held until the watcher has seen the stall
        release.set()

    stalled = threading.Event()
    try:
        lines = _watch(stall, threshold=0.2, on_stall=stalled)
    finally:
        release.set()
        worker.join(5)

    stalls = [m for m in lines.messages() if m.startswith("loop stalled ")]
    assert len(stalls) == 1
    assert "vault-scan: _scan_the_vault@test_loop_lag.py" in stalls[0]
    assert "loop[MainThread]" in stalls[0]


def test_an_idle_loop_reports_nothing() -> None:
    async def idle() -> None:
        await asyncio.sleep(0)

    # No elapsed virtual time: an overloaded test host must not invent an idle-loop stall.
    # The positive cases above still exercise real blocking and thread reports.
    lines = _watch(idle, clock=lambda: 0.0)
    assert lines.messages() == []


def test_a_stall_lasting_past_thirty_seconds_logs_a_still_stalled_line_every_thirty_seconds_and_a_final_total() -> None:
    # a2kay-e8fy: an 18-minute stall left one line, so the log looked quiet while the server was dead.
    now = [0.0]
    lines = _Lines()
    logger = logging.getLogger("tests.loop_lag.cadence")
    logger.addHandler(lines)
    logger.setLevel(logging.INFO)
    dog = LoopLagWatchdog(logger, stage=lambda: "ready", threshold=0.5, interval=0.1, clock=lambda: now[0])
    try:
        for at in (1.0, 10.0, 29.0, 31.0, 40.0, 60.0, 61.0, 95.0):  # the loop never beats in between
            now[0] = at
            dog.look()
        warnings = [m for _, level, m in lines.records if level == logging.WARNING]
        assert [m.split(";")[0] for m in warnings] == [
            "loop stalled 0.90s (stage: ready)",
            "loop still stalled 30.90s (stage: ready)",
            "loop still stalled 60.90s (stage: ready)",
            "loop still stalled 94.90s (stage: ready)",
        ]  # one line at the threshold, then one per 30 s of stall; none for the looks between
        assert all("threads:" in m for m in warnings)
    finally:
        logger.removeHandler(lines)


@pytest.mark.parametrize(
    ("env", "threshold"),
    [({}, DEFAULT_THRESHOLD), ({"A2KAY_LOOP_LAG_THRESHOLD": " "}, DEFAULT_THRESHOLD), ({"A2KAY_LOOP_LAG_THRESHOLD": "1.5"}, 1.5)],
)
def test_the_threshold_comes_from_the_environment(env: dict[str, str], threshold: float) -> None:
    assert lag_threshold(env) == threshold


@pytest.mark.parametrize("bad", ["fast", "0", "-1"])
def test_a_threshold_that_is_not_positive_seconds_is_refused(bad: str) -> None:
    with pytest.raises(ValueError, match="A2KAY_LOOP_LAG_THRESHOLD"):
        lag_threshold({"A2KAY_LOOP_LAG_THRESHOLD": bad})
