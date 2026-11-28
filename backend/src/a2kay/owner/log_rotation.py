"""Keep a log the server holds open within its cap while it runs (a2kay-x7xr).

``rotate_log`` rolls at the next start only, so a long-lived server grew its log without bound. The
server's handle is append-mode on the same inode, so the log can be rolled in place: copy it to ``.1``
(shifting the older rolls), then truncate it. The writer's next line lands at the new end of the same file.
"""

from __future__ import annotations

import shutil
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path


def trim_in_place(path: Path, *, max_bytes: int, keep: int) -> bool:
    """Roll ``path`` to ``path.1`` (and the older rolls down to ``.keep``) when it holds more than ``max_bytes``.

    Returns whether it rolled. A log that is missing, or within its cap, is left as it is.
    """
    try:
        if path.stat().st_size <= max_bytes:
            return False
    except FileNotFoundError:
        return False
    for number in range(keep, 1, -1):
        older = path.with_name(f"{path.name}.{number - 1}")
        if older.exists():
            older.replace(path.with_name(f"{path.name}.{number}"))
    shutil.copyfile(path, path.with_name(f"{path.name}.1"))
    with path.open("r+b") as held:
        held.truncate(0)
    return True


__all__ = ["trim_in_place"]
