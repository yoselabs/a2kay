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

DEFAULT_THRESHOLD = 0.5
DEFAULT_INTERVAL = 0.1
REPEAT_EVERY = 30.0
FRAMES_PER_THREAD = 3
MAX_THREADS = 8
_IDLE_FILES = frozenset({"threading.py", "queue.py", "selectors.py", "thread.py", "_base.py"})


THRESHOLD_ENV = "A2KAY_LOOP_LAG_THRESHOLD"


def lag_threshold(environ: Mapping[str, str]) -> float:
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
        now = self._clock()
        late = now - self._beat - self._interval
        if late < self._threshold:
            return
        if not self._reported:
            self._reported = True
            self._reported_at = now
            self._log.warning("loop stalled %.2fs (stage: %s); threads: %s", late, self._stage(), self._threads())
        elif now - self._reported_at >= self._repeat_every:
            self._reported_at = now
            self._log.warning("loop still stalled %.2fs (stage: %s); threads: %s", late, self._stage(), self._threads())

    def _threads(self) -> str:
        names = {t.ident: t.name for t in threading.enumerate()}
        own = threading.get_ident()
        shown: list[str] = []
        for ident, frame in sys._current_frames().items():  # noqa: SLF001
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
