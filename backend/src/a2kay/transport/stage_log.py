"""The startup told as it happens: each readiness stage logged at info (ADR 0066 decision 5).

``docker logs`` is the operator's first look at a slow or stuck start, so the stages are a
story there too: each one's start, its progress at a bounded rate (a large vault reports
thousands of files; the log gets a line every ``interval`` seconds and the last one), its
end with how long it took, then ``ready`` — or the refusal and its reason.
"""

from __future__ import annotations

import logging
import logging.handlers
import queue
import time
from datetime import UTC, datetime
from typing import TYPE_CHECKING, TextIO, override

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.transport.readiness import Event, Readiness, Stage

#: The logger the startup speaks through; ``serve`` gives it a handler on stdout.
STARTUP_LOGGER = "a2kay.startup"
#: Seconds between two progress lines of one stage.
PROGRESS_INTERVAL = 5.0
#: Days of daily log files kept beside the live one.
KEEP_DAYS = 30


class _Stamped(logging.Formatter):
    """``<ISO time with offset> a2kay: <message>``: the one place a line gets its timestamp."""

    def __init__(self) -> None:
        super().__init__("%(asctime)s a2kay: %(message)s")

    @override
    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:
        return datetime.fromtimestamp(record.created, UTC).astimezone().isoformat(timespec="milliseconds")


class StageLog:
    """A readiness listener that logs each stage's start, bounded progress and end."""

    def __init__(self, logger: logging.Logger, *, interval: float = PROGRESS_INTERVAL, clock: Callable[[], float] = time.monotonic) -> None:
        self._log = logger
        self._interval = interval
        self._clock = clock
        self._started = 0.0
        self._last = 0.0

    def __call__(self, event: Event, stage: Stage) -> None:
        now = self._clock()
        if event == "start":
            self._started = self._last = now
            self._log.info("%s: %s", stage.name, stage.message)
        elif event == "progress":
            final = stage.total is not None and stage.done == stage.total
            if final or now - self._last >= self._interval:
                self._last = now
                self._log.info("%s: %s of %s", stage.name, stage.done, stage.total)
        elif event == "end":
            self._log.info("%s: done in %.1fs", stage.name, now - self._started)
        elif event == "ready":
            self._log.info("ready")
        else:
            self._log.error("refused: %s", stage.message)


def log_stages(readiness: Readiness, stream: TextIO, *, log_file: Path | None = None) -> Callable[[], None]:
    """Log the startup to ``stream`` at info: a handler on :data:`STARTUP_LOGGER` and a
    :class:`StageLog` on ``readiness``. The returned callable undoes both.

    With ``log_file`` the same lines also go to that file, which rolls at midnight to a dated
    name (``daemon.log.2026-11-16``) and keeps :data:`KEEP_DAYS` days: the server's log is its own.

    The loop only enqueues a line; a listener thread formats it and writes the stream. A write
    to a blocked pipe, or a flush held up behind another thread's native library load (the
    embedder's ``llama`` load stalled a flush for 1.9 s, a2kay-6x01.48), then never stalls the
    loop. Undoing drains the queue, so every line logged before it is written when it returns."""
    logger = logging.getLogger(STARTUP_LOGGER)
    handlers: list[logging.Handler] = [logging.StreamHandler(stream)]
    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.handlers.TimedRotatingFileHandler(log_file, when="midnight", backupCount=KEEP_DAYS, encoding="utf-8"))
    for handler in handlers:
        handler.setFormatter(_Stamped())
    lines: queue.SimpleQueue[logging.LogRecord] = queue.SimpleQueue()
    listener = logging.handlers.QueueListener(lines, *handlers)
    listener.start()
    queued = logging.handlers.QueueHandler(lines)
    logger.addHandler(queued)
    logger.setLevel(logging.INFO)
    # This handler is the one voice: a root handler (a library's basicConfig) would write each line again.
    was_propagating, logger.propagate = logger.propagate, False
    unsubscribe = readiness.subscribe(StageLog(logger))

    def undo() -> None:
        unsubscribe()
        logger.removeHandler(queued)
        listener.stop()
        for handler in handlers:
            handler.close()
        logger.propagate = was_propagating

    return undo


__all__ = ["KEEP_DAYS", "PROGRESS_INTERVAL", "STARTUP_LOGGER", "StageLog", "log_stages"]
