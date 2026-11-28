"""One background worker for the supervisor's blocking calls (menubar-off-main-thread).

``OwnerDaemon.start()`` blocks until the serve child is up — minutes on a cold index.
Called on the AppKit main thread it froze the menu: no icon, no clicks, no Quit. The app
hands start, supervise and restart to this worker and paints from the daemon's state.

One call at a time: a submit while a call runs is dropped, not queued — the next tick
asks again, so a backlog of supervise calls never piles up behind a slow start.
rumps-free, so it is unit-tested without the desktop extra.
"""

from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

_log = logging.getLogger(__name__)


class Worker:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    @property
    def busy(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    def submit(self, call: Callable[[], object]) -> bool:
        """Run ``call`` on a background thread; ``False`` (and nothing run) while busy."""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return False
            self._thread = threading.Thread(target=self._run, args=(call,), name="a2kay-menubar-worker", daemon=True)
            self._thread.start()
            return True

    def close(self, timeout: float) -> None:
        """Wait up to ``timeout`` seconds for the running call, so Quit exits with no
        Python thread mid-call."""
        with self._lock:
            thread = self._thread
        if thread is not None:
            thread.join(timeout)

    @staticmethod
    def _run(call: Callable[[], object]) -> None:
        try:
            call()
        except Exception:  # noqa: BLE001 — a failed call must not kill the worker; the supervisor settles its own state
            _log.exception("menu-bar worker call failed")


__all__ = ["Worker"]
