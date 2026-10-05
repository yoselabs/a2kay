"""The one-owner rule is an explicit lock file (serve-single-owner, sqlite-graph-and-logs D6).

`owner.lock` in the instance's derived-data dir, held with `flock` for the owner's
lifetime. A second process refuses with `OwnerConflictError` (code `owner_conflict`); the
kernel drops the lock when its holder dies, `kill -9` included. Within one process the
lock is re-entrant, as DuckDB's file lock was: tests build two `Components` over one vault.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import textwrap
from typing import TYPE_CHECKING

import pytest

from a2kay.app import build_components
from a2kay.core.owner_lock import OwnerLock
from a2kay.core.typed_errors import OwnerConflictError
from tests._vault import init_and_build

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


def _hold(lock_path: Path, vault: Path) -> subprocess.Popen[str]:
    """A second process that holds the lock until its stdin closes."""
    holder = subprocess.Popen(
        [sys.executable, "-c", _HOLDER, str(lock_path), str(vault)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    assert holder.stdout is not None
    assert holder.stdout.readline().strip() == "READY"
    return holder


def _release(holder: subprocess.Popen[str]) -> None:
    if holder.poll() is None:
        assert holder.stdin is not None
        holder.stdin.write("\n")
        holder.stdin.flush()
        holder.wait(timeout=10)


def _can_acquire_elsewhere(lock_path: Path, vault: Path) -> bool:
    probe = (
        "import sys\nfrom pathlib import Path\nfrom a2kay.core.owner_lock import OwnerLock\n"
        "OwnerLock.acquire(Path(sys.argv[1]), vault=Path(sys.argv[2]))\n"
    )
    return subprocess.run([sys.executable, "-c", probe, str(lock_path), str(vault)], capture_output=True, check=False).returncode == 0


@pytest.fixture
def held(tmp_path: Path) -> Iterator[subprocess.Popen[str]]:
    holder = _hold(tmp_path / "owner.lock", tmp_path / "vault")
    try:
        yield holder
    finally:
        _release(holder)


def test_a_second_process_refuses_with_owner_conflict(tmp_path: Path, held: subprocess.Popen[str]) -> None:
    """serve-single-owner "A second server refuses"."""
    with pytest.raises(OwnerConflictError) as caught:
        OwnerLock.acquire(tmp_path / "owner.lock", vault=tmp_path / "vault")
    assert caught.value.code == "owner_conflict"
    assert "already serving" in str(caught.value)
    assert caught.value.details["vault"] == str(tmp_path / "vault")
    assert caught.value.details["pid"] == held.pid


def test_a_killed_owner_leaves_no_lock(tmp_path: Path) -> None:
    """serve-single-owner "A killed owner leaves no lock"."""
    holder = _hold(tmp_path / "owner.lock", tmp_path / "vault")
    os.kill(holder.pid, signal.SIGKILL)
    holder.wait(timeout=10)

    lock = OwnerLock.acquire(tmp_path / "owner.lock", vault=tmp_path / "vault")
    lock.release()


def test_one_process_may_take_it_twice_and_frees_it_at_the_last_release(tmp_path: Path) -> None:
    first = OwnerLock.acquire(tmp_path / "owner.lock", vault=tmp_path / "vault")
    second = OwnerLock.acquire(tmp_path / "owner.lock", vault=tmp_path / "vault")
    first.release()
    first.release()  # idempotent: one handle releases once
    assert not _can_acquire_elsewhere(tmp_path / "owner.lock", tmp_path / "vault")
    second.release()
    assert _can_acquire_elsewhere(tmp_path / "owner.lock", tmp_path / "vault")


def test_a_child_process_does_not_inherit_the_lock(tmp_path: Path) -> None:
    lock = OwnerLock.acquire(tmp_path / "owner.lock", vault=tmp_path / "vault")
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], close_fds=False)
    try:
        lock.release()
        assert _can_acquire_elsewhere(tmp_path / "owner.lock", tmp_path / "vault"), "the sleeping child kept the lock"
    finally:
        child.kill()
        child.wait(timeout=10)


def test_build_components_refuses_before_touching_a_derived_file(tmp_path: Path) -> None:
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    layout = c.layout
    c.close()
    legacy = layout.derived_root / "graph.duckdb"
    legacy.write_bytes(b"fictional old graph")
    holder = _hold(layout.owner_lock, layout.vault_root)
    try:
        with pytest.raises(OwnerConflictError):
            build_components("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
        assert legacy.exists(), "the old graph is removed only by the owner"
    finally:
        _release(holder)


def test_close_releases_the_lock(tmp_path: Path) -> None:
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    assert not _can_acquire_elsewhere(c.layout.owner_lock, c.layout.vault_root)
    c.close()
    assert _can_acquire_elsewhere(c.layout.owner_lock, c.layout.vault_root)
