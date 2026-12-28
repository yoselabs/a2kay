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

STARTUP_LOGGER = "a2kay.startup"
PROGRESS_INTERVAL = 5.0
KEEP_DAYS = 30


class _Stamped(logging.Formatter):
    def __init__(self) -> None:
        super().__init__("%(asctime)s a2kay: %(message)s")

    @override
    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:
        return datetime.fromtimestamp(record.created, UTC).astimezone().isoformat(timespec="milliseconds")


class StageLog:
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
