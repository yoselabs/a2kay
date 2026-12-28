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
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return False
            self._thread = threading.Thread(target=self._run, args=(call,), name="a2kay-menubar-worker", daemon=True)
            self._thread.start()
            return True

    def close(self, timeout: float) -> None:
        with self._lock:
            thread = self._thread
        if thread is not None:
            thread.join(timeout)

    @staticmethod
    def _run(call: Callable[[], object]) -> None:
        try:
            call()
        except Exception:  # noqa: BLE001
            _log.exception("menu-bar worker call failed")


__all__ = ["Worker"]
