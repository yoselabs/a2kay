from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from process_lock import LockHeldError, ProcessLock

from a2kay.core.typed_errors import OwnerConflictError

if TYPE_CHECKING:
    from pathlib import Path

OWNER_CONFLICT_PHRASE = "is already serving vault"


@dataclass
class OwnerLock:
    """One handle on this process's ownership of a vault. :meth:`release` is idempotent."""

    path: Path
    _lock: ProcessLock

    @classmethod
    def acquire(cls, path: Path, *, vault: Path, timeout: float = 0.0) -> OwnerLock:
        try:
            lock = ProcessLock.acquire(path, timeout=timeout)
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
        self._lock.release()


__all__ = ["OwnerLock"]
