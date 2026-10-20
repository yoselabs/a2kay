"""What a starting server is still waiting for: its readiness stages (ADR 0066 decision 5).

One :class:`Readiness` lives for the whole process and exists before anything else, so
``/healthz`` can answer from the first second. The boot reports into it as it goes: a stage
begins (``opening``, ``indexing``; a deployment adds ``cloning`` and ``models`` before the
vault opens), reports progress, and ends. Once every stage ended the server is ready, unless
a *blocker* holds it: a condition checked on each read, such as the conflict lock, which
can come and go after the boot.

Listeners hear every change (the stage log is one), on the thread that made it: a stage
that runs in a worker thread reports from there.
"""

from __future__ import annotations

import contextlib
import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

#: What a listener hears: a stage began, moved, ended; the boot finished; it was refused.
type Event = Literal["start", "progress", "end", "ready", "refused"]
type Listener = Callable[[Event, "Stage"], None]
#: A condition that holds a booted server back while it lasts; ``None`` when it does not.
type Blocker = Callable[[], "Stage | None"]


@dataclass(frozen=True)
class Stage:
    """One thing the server waits for, as ``/healthz`` and the log name it."""

    name: str
    message: str
    done: int | None = None
    total: int | None = None
    #: The files a stage is about (the conflict lock's conflicted files).
    files: tuple[str, ...] = ()

    def to_json(self) -> dict[str, object]:
        out: dict[str, object] = {"stage": self.name, "message": self.message}
        if self.total is not None:
            out["progress"] = {"done": self.done or 0, "total": self.total}
        if self.files:
            out["files"] = list(self.files)
        return out


STARTING = Stage("starting", "the server is starting")
READY = Stage("ready", "ready")


class Readiness:
    """The process's readiness: the running stage, the blockers, a refusal, the listeners."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._running: Stage | None = STARTING
        self._booted = False
        self._refused: Stage | None = None
        self._blockers: list[Blocker] = []
        self._listeners: list[Listener] = []

    def subscribe(self, listener: Listener) -> Callable[[], None]:
        """Hear every change from now on; the returned callable stops it."""
        with self._lock:
            self._listeners.append(listener)

        def unsubscribe() -> None:
            with self._lock, contextlib.suppress(ValueError):
                self._listeners.remove(listener)

        return unsubscribe

    def add_blocker(self, blocker: Blocker) -> Callable[[], None]:
        """Hold the server back while ``blocker`` names a stage; the returned callable removes it."""
        with self._lock:
            self._blockers.append(blocker)

        def remove() -> None:
            with self._lock, contextlib.suppress(ValueError):
                self._blockers.remove(blocker)

        return remove

    @contextlib.contextmanager
    def stage(self, name: str, message: str) -> Generator[None]:
        """Run one stage for the body: begun on entry, ended when the body returns.

        A body that raises leaves the stage named, so the refusal that follows says where."""
        self._set(Stage(name, message), "start")
        yield
        with self._lock:
            ended = self._running
            self._running = None
        if ended is not None:
            self._emit("end", ended)

    def progress(self, done: int, total: int) -> None:
        """The running stage is ``done`` of ``total``; nothing when no stage runs."""
        with self._lock:
            running = self._running
        if running is None or running is STARTING:
            return
        self._set(Stage(running.name, running.message, done=done, total=total), "progress")

    def ready(self) -> None:
        """Every stage ended: the server is ready but for its blockers."""
        with self._lock:
            self._running, self._booted = None, True
        self._emit("ready", READY)

    def refuse(self, reason: str) -> None:
        """The server will not start: ``reason`` is what it says from now on."""
        refused = Stage("refused", reason)
        with self._lock:
            self._refused = refused
        self._emit("refused", refused)

    def current(self) -> Stage:
        """What the server waits for now, or :data:`READY`.

        A refusal wins, then a blocker (it holds even a stage still running), then the
        running stage."""
        with self._lock:
            refused, running, booted, blockers = self._refused, self._running, self._booted, tuple(self._blockers)
        if refused is not None:
            return refused
        for blocker in blockers:
            held = blocker()
            if held is not None:
                return held
        if running is not None:
            return running
        return READY if booted else STARTING

    def _set(self, stage: Stage, event: Event) -> None:
        with self._lock:
            self._running = stage
        self._emit(event, stage)

    def _emit(self, event: Event, stage: Stage) -> None:
        with self._lock:
            listeners = tuple(self._listeners)
        for listener in listeners:
            listener(event, stage)


__all__ = ["READY", "STARTING", "Blocker", "Event", "Listener", "Readiness", "Stage"]
