"""The one-owner rule: an exclusive ``flock`` on ``owner.lock``, held for the owner's life.

One process per vault owns its writable derived state (serve-single-owner). The lock is the
shelf's ``process-lock``: exclusive and non-blocking, released by the kernel when its holder
dies (``kill -9`` included), re-entrant within a process until the last release, and not
inherited by a job subprocess. This module is a2kay's seam over it: a held lock becomes
:class:`OwnerConflictError`, the clean "one session at a time" refusal naming the vault and
the holder's pid when it wrote one.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from process_lock import LockHeldError, ProcessLock

from a2kay.core.typed_errors import OwnerConflictError

if TYPE_CHECKING:
    from pathlib import Path

#: The phrase every owner-conflict refusal carries. `a2kay serve` prints the refusal and exits,
#: and the supervisor reads its log for this phrase to tell a lost vault from a crash.
OWNER_CONFLICT_PHRASE = "is already serving vault"


@dataclass
class OwnerLock:
    """One handle on this process's ownership of a vault. :meth:`release` is idempotent."""

    path: Path
    _lock: ProcessLock

    @classmethod
    def acquire(cls, path: Path, *, vault: Path) -> OwnerLock:
        """Own the vault whose lock file is ``path``, or raise :class:`OwnerConflictError`."""
        try:
            lock = ProcessLock.acquire(path)
        except LockHeldError as exc:
            msg = (
                f"a2kay {OWNER_CONFLICT_PHRASE} {vault} in another session "
                "(that process holds the write lock). Only one session per vault is "
                "supported until multi-session (local-owner) serving lands."
            )
            raise OwnerConflictError(
                msg,
                hint=(
                    "Close the other a2kay session, or wait for it to exit, then retry. "
                    "If the macOS login item runs it, `a2kay owner-login-item stop` pauses it "
                    "(launchd restarts a killed server) and `a2kay owner-login-item start` resumes it."
                ),
                details={"vault": str(vault), "pid": exc.pid},
                cause=exc,
            ) from exc
        return cls(path=lock.path, _lock=lock)

    def release(self) -> None:
        """Give up this handle; the lock goes when the process's last handle does."""
        self._lock.release()


__all__ = ["OwnerLock"]
