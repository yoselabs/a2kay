from __future__ import annotations

import os

READ_ONLY_ENV = "A2KAY_READ_ONLY"

SYNC_PRINCIPAL = "sync"


def read_only() -> bool:
    return os.environ.get(READ_ONLY_ENV, "").strip().lower() in {"1", "true", "yes", "on"}
