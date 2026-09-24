"""Owner-conflict detection for the single-owner serve invariant.

One process per vault holds the DuckDB write locks. The local-owner bridge
(``a2kay.owner``) lets many clients share that one ``serve``; it does not lift the
lock, so a second process that opens the stores still fails. When a second process opens
the stores, DuckDB raises an ``IOException`` — the same class it raises for a
missing file or a corrupt header — and the shelf's
:func:`duckdb_sidecar.is_lock_conflict` is what separates the two. This module
turns *that specific* failure into a typed :class:`OwnerConflictError`, so the serve
entrypoint can refuse with a clear, human-readable message instead of leaking an
opaque ``-32000`` traceback.

The message signature used to be matched here. It belongs to the sidecar package,
which pins it with a real two-process test rather than an exception built by hand;
a2kay's part is the vault-shaped refusal, not the vendor string.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, TypeVar

import duckdb
from duckdb_sidecar import is_lock_conflict

from a2kay.core.typed_errors import OwnerConflictError

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

T = TypeVar("T")


def open_stores_or_conflict(open_stores: Callable[[], T], *, vault: Path) -> T:
    """Run ``open_stores`` (which opens the DuckDB sidecars), translating a
    lock-contention failure into :class:`OwnerConflictError`.

    Any non-lock failure propagates unchanged, so it keeps its real error.
    """
    try:
        return open_stores()
    except duckdb.IOException as exc:
        if not is_lock_conflict(exc):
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


__all__ = ["open_stores_or_conflict"]
