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

The TIMEOUT test is the exception and does not read that sentinel: a job killed at
one second may not have got as far as writing it, which is a property of how loaded
the machine is rather than of the code. It asks the registry what was minted instead.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, override

import pytest

from a2kay.core.layout import VaultLayout
from a2kay.core.leases import LeaseRegistry
from a2kay.core.typed_errors import TrustRequiredError
from a2kay.services.jobs.spawner import JobSpawner
from a2kay.services.jobs.trust import TrustStore

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping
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


class _RecordingRegistry(LeaseRegistry):
    """A registry that remembers what it minted, so a test can ask about a revoked token.

    The timeout test cannot read the token back off the child: its whole premise is a
    job killed at 1s, and under load the interpreter has not finished starting by then,
    so the sentinel the child writes may not exist yet (a2kay-kjd — this failed a full
    `make check` twice, both times on a run past 13 minutes). What the test is ABOUT is
    the lease lifecycle, which the registry knows without asking the child at all.
    """

    def __init__(self) -> None:
        super().__init__()
        self.minted: list[str] = []
        self.claims: list[Mapping[str, Any]] = []

    @override
    def mint(self, *, scopes: Iterable[str], subject: str, claims: Mapping[str, Any] | None = None) -> str:
        token = super().mint(scopes=scopes, subject=subject, claims=claims)
        self.minted.append(token)
        self.claims.append(dict(claims or {}))
        return token


def test_each_run_gets_its_own_run_id_on_its_lease(tmp_path: Path) -> None:
    """The run id rides the lease, so every history commit of one run can name it."""
    layout = _layout(tmp_path)
    _write_job(layout, "ok", tail="return 'done'", sentinel=tmp_path / "token.txt")
    _trust(layout)
    leases = _RecordingRegistry()
    spawner = JobSpawner(layout, leases)

    spawner.run("ok", spoke_url="http://spoke/mcp/")
    spawner.run("ok", spoke_url="http://spoke/mcp/")

    runs = [c.get("run_id") for c in leases.claims]
    assert all(isinstance(r, str) and r for r in runs)
    assert len(set(runs)) == 2


def test_lease_is_revoked_when_the_job_times_out(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    sentinel = tmp_path / "token.txt"
    _write_job(layout, "slow", tail="import time; time.sleep(30)", timeout=1, sentinel=sentinel)
    _trust(layout)
    leases = _RecordingRegistry()

    result = JobSpawner(layout, leases).run("slow", spoke_url="http://spoke/mcp/")

    assert result.status == "timed-out"
    assert len(leases.minted) == 1, "the spawner mints exactly one lease per run"
    assert leases.resolve(leases.minted[0]) is None  # revoked despite the timeout
    # ...and the registry is still usable, which `assert leases.resolve` did not check:
    # a bound method is always truthy, so that line asserted nothing (a2kay-98d).
    fresh = leases.mint(scopes={"jobs"}, subject="job:next")
    assert leases.resolve(fresh) is not None


def test_untrusted_vault_is_refused_before_minting_or_spawning(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    sentinel = tmp_path / "token.txt"
    _write_job(layout, "ok", tail="return 'done'", sentinel=sentinel)
    leases = LeaseRegistry()

    with pytest.raises(TrustRequiredError):
        JobSpawner(layout, leases).run("ok", spoke_url="http://spoke/mcp/")

    assert not sentinel.exists()  # never spawned
