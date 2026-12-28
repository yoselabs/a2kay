from __future__ import annotations

import os
import threading
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

PARENT_GONE_EXIT = 75
DEFAULT_POLL = 1.0


def die_with_parent(
    parent: int,
    *,
    poll: float = DEFAULT_POLL,
    getppid: Callable[[], int] = os.getppid,
    leave: Callable[[int], object] = os._exit,
) -> threading.Thread:

    def watch() -> None:
        while getppid() == parent:
            time.sleep(poll)
        _ = leave(PARENT_GONE_EXIT)

    thread = threading.Thread(target=watch, name="parent-watch", daemon=True)
    thread.start()
    return thread


__all__ = ["DEFAULT_POLL", "PARENT_GONE_EXIT", "die_with_parent"]
