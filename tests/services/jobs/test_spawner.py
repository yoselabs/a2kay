"""JobSpawner: lease lifecycle around a loopback subprocess (a2kay-job-loopback).

The spawner is the kernel a future scheduler drives: it mints a lease on the
serve process's shared ``LeaseRegistry``, spawns the job with the spoke
coordinates in its env, and revokes the lease on exit — success, failure, OR
timeout, so no live token ever leaks. Trust-gating still refuses untrusted
vaults before anything is spawned or minted.

These tests don't stand up a real spoke (that's the e2e). The spawned job reads
its lease token out of the env and writes it to a sentinel file, proving the
mint reached the child; the spawner then revokes it. The job never calls a
``ctx`` method, so the lazy spoke client never tries to connect.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.layout import VaultLayout
from a2kay.core.leases import LeaseRegistry
from a2kay.core.typed_errors import TrustRequiredError
from a2kay.services.jobs.spawner import JobSpawner
from a2kay.services.jobs.trust import TrustStore

if TYPE_CHECKING:
    from pathlib import Path

# A job that records the lease token it was handed, then returns / fails / hangs.
_CAPTURE_TMPL = (
    "import os\n"
    "from pathlib import Path\n"
    "__a2kay_job__ = {{'name': {name!r}, 'timeout_seconds': {timeout}}}\n"
    "def run(ctx):\n"
    "    Path({sentinel!r}).write_text(os.environ.get('A2KAY_SPOKE_TOKEN', ''))\n"
    "    {tail}\n"
)


def _layout(tmp_path: Path) -> VaultLayout:
    return VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")


def _write_job(layout: VaultLayout, name: str, *, tail: str, timeout: int = 60, sentinel: Path) -> None:
    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    src = _CAPTURE_TMPL.format(name=name, timeout=timeout, sentinel=str(sentinel), tail=tail)
    (layout.jobs_dir / f"{name}.py").write_text(src, encoding="utf-8")


def _trust(layout: VaultLayout) -> None:
    TrustStore(layout.trust_path).grant(layout.vault_root, layout.jobs_dir)


def test_lease_is_minted_for_the_run_and_revoked_after(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    sentinel = tmp_path / "token.txt"
    _write_job(layout, "ok", tail="return 'done'", sentinel=sentinel)
    _trust(layout)
    leases = LeaseRegistry()

    result = JobSpawner(layout, leases).run("ok", spoke_url="http://spoke/mcp/")

    assert result.status == "success", result.error
    handed = sentinel.read_text().strip()
    assert handed, "the job received no lease token in its env"
    # The token the child authenticated with no longer resolves — revoked on exit.
    assert leases.resolve(handed) is None


def test_lease_is_revoked_when_the_job_fails(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    sentinel = tmp_path / "token.txt"
    _write_job(layout, "boom", tail="raise ValueError('kaboom')", sentinel=sentinel)
    _trust(layout)
    leases = LeaseRegistry()

    result = JobSpawner(layout, leases).run("boom", spoke_url="http://spoke/mcp/")

    assert result.status == "failed"
    handed = sentinel.read_text().strip()
    assert leases.resolve(handed) is None  # revoked despite the failure


def test_lease_is_revoked_when_the_job_times_out(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    sentinel = tmp_path / "token.txt"
    _write_job(layout, "slow", tail="import time; time.sleep(30)", timeout=1, sentinel=sentinel)
    _trust(layout)
    leases = LeaseRegistry()

    result = JobSpawner(layout, leases).run("slow", spoke_url="http://spoke/mcp/")

    assert result.status == "timed-out"
    handed = sentinel.read_text().strip()
    assert leases.resolve(handed) is None  # revoked despite the timeout
    assert leases.resolve  # registry still usable


def test_untrusted_vault_is_refused_before_minting_or_spawning(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    sentinel = tmp_path / "token.txt"
    _write_job(layout, "ok", tail="return 'done'", sentinel=sentinel)
    leases = LeaseRegistry()

    with pytest.raises(TrustRequiredError):
        JobSpawner(layout, leases).run("ok", spoke_url="http://spoke/mcp/")

    assert not sentinel.exists()  # never spawned
