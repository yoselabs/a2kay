"""The one-owner rule is an explicit lock file (serve-single-owner, sqlite-graph-and-logs D6).

`owner.lock` in the instance's derived-data dir, held with `flock` for the owner's
lifetime. A second process refuses with `OwnerConflictError` (code `owner_conflict`). The
lock's own rules (killed holder, re-entrancy, close-on-exec) are the shelf's `process-lock`
and are tested there; these pin a2kay's seam over it.
"""

from __future__ import annotations

import subprocess
import sys
import textwrap
from typing import TYPE_CHECKING

import pytest
from any_proc.testing import Child, kill_group, start_child

from a2kay.core.owner_lock import OwnerLock
from a2kay.core.typed_errors import OwnerConflictError

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

_HOLDER = textwrap.dedent(
    """
    import sys
    from pathlib import Path
    from a2kay.core.owner_lock import OwnerLock
    lock = OwnerLock.acquire(Path(sys.argv[1]), vault=Path(sys.argv[2]))
    print("READY", flush=True)
    sys.stdin.readline()
    """
)


def _hold(lock_path: Path, vault: Path) -> Child:
    """A second process that holds the lock until its stdin closes."""
    holder = start_child(
        [sys.executable, "-c", _HOLDER, str(lock_path), str(vault)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    assert holder.stdout is not None
    assert holder.stdout.readline().strip() == "READY"
    return holder


def _release(holder: Child) -> None:
    if holder.poll() is None:
        assert holder.stdin is not None
        holder.stdin.write("\n")
        holder.stdin.flush()
        holder.wait(timeout=10)
    kill_group(holder)


@pytest.fixture
def held(tmp_path: Path) -> Iterator[Child]:
    holder = _hold(tmp_path / "owner.lock", tmp_path / "vault")
    try:
        yield holder
    finally:
        _release(holder)


def test_a_second_process_refuses_with_owner_conflict(tmp_path: Path, held: Child) -> None:
    """serve-single-owner "A second server refuses"."""
    with pytest.raises(OwnerConflictError) as caught:
        OwnerLock.acquire(tmp_path / "owner.lock", vault=tmp_path / "vault")
    assert caught.value.code == "owner_conflict"
    assert "already serving" in str(caught.value)
    assert caught.value.details["vault"] == str(tmp_path / "vault")
    assert caught.value.details["pid"] == held.pid
    # launchd restarts a killed server, so the hint names the supported way to pause it.
    assert "a2kay owner-login-item stop" in str(caught.value.hint)
