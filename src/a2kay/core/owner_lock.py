"""Owner-conflict detection for the single-owner serve invariant.

Until the local-owner bridge lands (see the ``serve-local-owner-bridge`` change),
one process per vault may hold the DuckDB write locks. When a second process opens
the stores, DuckDB raises an ``IOException`` whose message carries a stable
"Conflicting lock is held" signature. This module classifies *that specific* failure
into a typed :class:`OwnerConflictError` so the serve entrypoint can refuse with a
clear, human-readable message instead of leaking an opaque ``-32000`` traceback.

The match is deliberately narrow: any other IO/engine failure (missing file,
permission, corruption) keeps its own real error and is never reported as an
ownership conflict.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, TypeVar

import duckdb

from a2kay.core.typed_errors import OwnerConflictError

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

# Stable substring in DuckDB's lock-contention message (verified against duckdb 1.x):
#   IO Error: Could not set lock on file "...": Conflicting lock is held in ... (PID N) ...
_LOCK_SIGNATURE = "Conflicting lock is held"

T = TypeVar("T")


def is_owner_conflict(exc: BaseException) -> bool:
    """True iff ``exc`` is the DuckDB "another process holds the write lock" failure.

    Narrow by design: only a :class:`duckdb.IOException` carrying the lock-held
    signature qualifies, so unrelated IO errors are not misclassified.
    """
    return isinstance(exc, duckdb.IOException) and _LOCK_SIGNATURE in str(exc)


def open_stores_or_conflict(open_stores: Callable[[], T], *, vault: Path) -> T:
    """Run ``open_stores`` (which opens the DuckDB sidecars), translating a
    lock-contention failure into :class:`OwnerConflictError`.

    Any non-lock failure propagates unchanged, so it keeps its real error.
    """
    try:
        return open_stores()
    except duckdb.IOException as exc:
        if _LOCK_SIGNATURE not in str(exc):
            raise
        msg = (
            f"a2kay is already serving vault {vault} in another session "
            "(that process holds the write lock). Only one session per vault is "
            "supported until multi-session (local-owner) serving lands."
        )
        raise OwnerConflictError(
            msg,
            hint="Close the other a2kay session, or wait for it to exit, then retry.",
            details={"reason": "owner_conflict", "vault": str(vault)},
            cause=exc,
        ) from exc


__all__ = ["is_owner_conflict", "open_stores_or_conflict"]
