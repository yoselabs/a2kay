"""Read-only mode: ``A2KAY_READ_ONLY=1`` makes a server a window onto the vault, never a writer (ADR 0090).

Read at call time, not at import, so a process sees the owner's setting as it stands. The tool list and the
connect-time instructions are built once at start, so they follow the setting of that moment.
"""

from __future__ import annotations

import os

READ_ONLY_ENV = "A2KAY_READ_ONLY"

#: The principal of the history sync: the one writer a read-only server keeps (a fast-forward, never a merge or a push).
SYNC_PRINCIPAL = "sync"


def read_only() -> bool:
    """True when the environment asks for read-only mode (``1``, ``true``, ``yes`` or ``on``)."""
    return os.environ.get(READ_ONLY_ENV, "").strip().lower() in {"1", "true", "yes", "on"}
