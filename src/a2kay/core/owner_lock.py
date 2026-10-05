"""The one-owner rule: an exclusive ``flock`` on ``owner.lock``, held for the owner's life.

One process per vault owns its writable derived state (serve-single-owner). The rule used
to be a side effect of DuckDB's process-exclusive file lock; it is now stated here
(sqlite-graph-and-logs D6):

- **Exclusive, non-blocking.** A second process asking to own the vault gets
  :class:`OwnerConflictError` at once — the clean "one session at a time" refusal, with
  the holder's pid when it wrote one.
- **Released by the kernel.** A ``flock`` dies with its holder, ``kill -9`` included, so
  there is no stale-lock cleanup and no pid to trust. The pid in the file is a hint for
  the message, nothing more.
- **Re-entrant within a process.** Taking it twice in one process is two handles on one
  descriptor, released at the last ``release`` — as a second DuckDB open in one process
  succeeded. Not ``lockf``: a POSIX record lock is dropped when *any* descriptor on the
  file closes, so an unrelated ``open().close()`` would end ownership.
- **Not inherited.** The descriptor is close-on-exec (``os.open`` makes it so), so a job
  subprocess does not keep the lock after its parent lets go.
"""

from __future__ import annotations

import contextlib
import fcntl
import os
import threading
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from a2kay.core.typed_errors import OwnerConflictError

if TYPE_CHECKING:
    from pathlib import Path


@dataclass
class _Held:
    fd: int
    count: int = 0


_REGISTRY: dict[Path, _Held] = {}
_REGISTRY_LOCK = threading.Lock()


@dataclass
class OwnerLock:
    """One handle on this process's ownership of a vault. :meth:`release` is idempotent."""

    path: Path
    _released: bool = field(default=False, repr=False)

    @classmethod
    def acquire(cls, path: Path, *, vault: Path) -> OwnerLock:
        """Own the vault whose lock file is ``path``, or raise :class:`OwnerConflictError`."""
        key = path.resolve()
        with _REGISTRY_LOCK:
            held = _REGISTRY.get(key)
            if held is None:
                held = _Held(fd=_lock(key, vault=vault))
                _REGISTRY[key] = held
            held.count += 1
        return cls(path=key)

    def release(self) -> None:
        """Give up this handle; the lock goes when the process's last handle does."""
        if self._released:
            return
        self._released = True
        with _REGISTRY_LOCK:
            held = _REGISTRY.get(self.path)
            if held is None:
                return
            held.count -= 1
            if held.count == 0:
                del _REGISTRY[self.path]
                os.close(held.fd)  # closing the descriptor drops the flock


def _lock(path: Path, *, vault: Path) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        holder = _holder(fd)
        os.close(fd)
        msg = (
            f"a2kay is already serving vault {vault} in another session "
            "(that process holds the write lock). Only one session per vault is "
            "supported until multi-session (local-owner) serving lands."
        )
        raise OwnerConflictError(
            msg,
            hint="Close the other a2kay session, or wait for it to exit, then retry.",
            details={"vault": str(vault), "pid": holder},
            cause=exc,
        ) from exc
    except BaseException:
        os.close(fd)
        raise
    os.ftruncate(fd, 0)
    os.write(fd, f"{os.getpid()}\n".encode())
    return fd


def _holder(fd: int) -> int | None:
    """The pid the current holder wrote, when it is readable."""
    with contextlib.suppress(OSError, ValueError):
        return int(os.pread(fd, 32, 0).decode().strip())
    return None


__all__ = ["OwnerLock"]
