"""A job child ends when the server that started it is gone (a2kay-erqk).

``any_proc.run.call`` leaves a child running when its parent is stopped, by SIGTERM or SIGKILL. A job
under a stopped server then goes on against a spoke port nobody listens on: three 10 s attempts to open
the session, then a "Job X failed" ask on every call of the next server. The child watches its parent
instead: when it is adopted by another process, it leaves.
"""

from __future__ import annotations

import os
import threading
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

#: The exit code of a child whose server is gone (``EX_TEMPFAIL``: a rerun may succeed).
PARENT_GONE_EXIT = 75
#: Seconds between two looks at the parent.
DEFAULT_POLL = 1.0


def die_with_parent(
    parent: int,
    *,
    poll: float = DEFAULT_POLL,
    getppid: Callable[[], int] = os.getppid,
    leave: Callable[[int], object] = os._exit,  # a thread cannot raise SystemExit in the main one; this ends the process at once
) -> threading.Thread:
    """Start a daemon thread that calls ``leave(PARENT_GONE_EXIT)`` once ``getppid()`` is no longer ``parent``."""

    def watch() -> None:
        while getppid() == parent:
            time.sleep(poll)
        _ = leave(PARENT_GONE_EXIT)

    thread = threading.Thread(target=watch, name="parent-watch", daemon=True)
    thread.start()
    return thread


__all__ = ["DEFAULT_POLL", "PARENT_GONE_EXIT", "die_with_parent"]
