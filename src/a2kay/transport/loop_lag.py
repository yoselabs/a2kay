"""A stalled event loop reports itself, while it is stalled, with what was running (a2kay-6x01.48).

A loop that waits for the GIL, or is blocked in a call, cannot log its own stall. So the stall is
seen from outside: a task on the loop wakes every ``interval`` and stamps a heartbeat, and a
watcher thread (never the loop) compares that stamp with the clock. When the heartbeat is late
by more than ``threshold`` the thread logs one warning: how late, the readiness stage, and the
innermost frames of every busy Python thread (``sys._current_frames``). One line when the stall starts and
one more every ``REPEAT_EVERY`` seconds while it lasts; when the loop wakes again it logs the stall's end
with its total. The cost is a task tick every ``interval`` and a
thread wake every ``interval``: nothing a profile shows.

Limit: the watcher is a Python thread, so it needs the GIL to report. A holder that never releases it
(a C call such as a tokenizer parse) delays the line until the call returns; the frames are then
those of the moment the watcher ran.
"""

from __future__ import annotations

import asyncio
import contextlib
import sys
import threading
import time
from pathlib import PurePath
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Callable, Mapping
    from logging import Logger
    from types import FrameType

#: A stall is reported once the loop is this many seconds late.
DEFAULT_THRESHOLD = 0.5
#: Seconds between two heartbeats (and two looks of the watcher thread).
DEFAULT_INTERVAL = 0.1
#: A stall that goes on is reported again this often, so a long one never leaves the log quiet (a2kay-e8fy).
REPEAT_EVERY = 30.0
#: Frames shown per thread, innermost first; threads shown per report.
FRAMES_PER_THREAD = 3
MAX_THREADS = 8
#: A thread whose innermost frame is in one of these files is parked, not running anything.
_IDLE_FILES = frozenset({"threading.py", "queue.py", "selectors.py", "thread.py", "_base.py"})


#: The environment variable that sets the threshold, in seconds.
THRESHOLD_ENV = "A2KAY_LOOP_LAG_THRESHOLD"


def lag_threshold(environ: Mapping[str, str]) -> float:
    """The stall threshold: ``A2KAY_LOOP_LAG_THRESHOLD`` seconds, else :data:`DEFAULT_THRESHOLD`; a bad value is refused."""
    raw = environ.get(THRESHOLD_ENV, "").strip()
    if not raw:
        return DEFAULT_THRESHOLD
    try:
        value = float(raw)
    except ValueError:
        value = 0.0
    if value <= 0:
        msg = f"{THRESHOLD_ENV}={raw!r} is not a positive number of seconds"
        raise ValueError(msg)
    return value


def _frames(frame: FrameType | None) -> list[str]:
    out: list[str] = []
    while frame is not None and len(out) < FRAMES_PER_THREAD:
        out.append(f"{frame.f_code.co_name}@{PurePath(frame.f_code.co_filename).name}:{frame.f_lineno}")
        frame = frame.f_back
    return out


class LoopLagWatchdog:
    """Heartbeat task on the loop plus a watcher thread that logs the stall as it happens."""

    def __init__(
        self,
        logger: Logger,
        *,
        stage: Callable[[], str],
        threshold: float = DEFAULT_THRESHOLD,
        interval: float = DEFAULT_INTERVAL,
        repeat_every: float = REPEAT_EVERY,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._log = logger
        self._stage = stage
        self._threshold = threshold
        self._interval = interval
        self._repeat_every = repeat_every
        self._clock = clock
        self._beat = clock()
        self._reported = False
        self._reported_at = 0.0
        self._loop_ident = 0
        self._stop = threading.Event()

    @contextlib.asynccontextmanager
    async def watching(self) -> AsyncGenerator[None]:
        """Watch the running loop for the body's duration."""
        self._loop_ident = threading.get_ident()
        self._beat = self._clock()
        self._reported = False
        self._stop.clear()
        thread = threading.Thread(target=self._watch, name="loop-lag-watchdog", daemon=True)
        thread.start()
        beat = asyncio.create_task(self._heartbeat())
        try:
            yield
        finally:
            self._stop.set()
            _ = beat.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await beat
            thread.join(timeout=1.0)

    async def _heartbeat(self) -> None:
        while True:
            await asyncio.sleep(self._interval)
            now = self._clock()
            late = now - self._beat - self._interval
            was_reported, self._reported = self._reported, False
            self._beat = now
            if was_reported:
                self._log.info("loop stall over after %.2fs (stage: %s)", late, self._stage())

    def _watch(self) -> None:
        while not self._stop.wait(self._interval):
            self.look()

    def look(self) -> None:
        """One look of the watcher thread: report a new stall, or repeat the report of one that goes on.

        Public so a test can drive it with a fake clock.
        """
        now = self._clock()
        late = now - self._beat - self._interval
        if late < self._threshold:
            return
        if not self._reported:
            self._reported = True  # before the log call: the loop's wake-up must see it
            self._reported_at = now
            self._log.warning("loop stalled %.2fs (stage: %s); threads: %s", late, self._stage(), self._threads())
        elif now - self._reported_at >= self._repeat_every:
            self._reported_at = now
            self._log.warning("loop still stalled %.2fs (stage: %s); threads: %s", late, self._stage(), self._threads())

    def _threads(self) -> str:
        names = {t.ident: t.name for t in threading.enumerate()}
        own = threading.get_ident()
        shown: list[str] = []
        for ident, frame in sys._current_frames().items():  # noqa: SLF001 — the stdlib's documented way to see every thread
            if ident == own:
                continue
            is_loop = ident == self._loop_ident
            frames = _frames(frame)
            if not is_loop and PurePath(frame.f_code.co_filename).name in _IDLE_FILES:
                continue
            label = f"loop[{names.get(ident, ident)}]" if is_loop else str(names.get(ident, ident))
            shown.append(f"{label}: {' < '.join(frames)}")
        shown.sort(key=lambda s: not s.startswith("loop["))
        return " | ".join(shown[:MAX_THREADS])


__all__ = ["DEFAULT_INTERVAL", "DEFAULT_THRESHOLD", "REPEAT_EVERY", "THRESHOLD_ENV", "LoopLagWatchdog", "lag_threshold"]
