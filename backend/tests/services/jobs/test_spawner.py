from __future__ import annotations

from typing import TYPE_CHECKING, override

import pytest

from a2kay.core.typed_errors import TrustRequiredError
from a2kay.core.vault.layout import VaultLayout
from a2kay.core.writes.leases import LeaseRegistry
from a2kay.services.jobs.history import JobRunResult
from a2kay.services.jobs.spawner import JobSpawner
from a2kay.services.jobs.trust import TrustStore

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping
    from pathlib import Path

    from a2kay.services.jobs.manifest import JobRecord

_INBOX_TMPL = (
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
    src = _INBOX_TMPL.format(name=name, timeout=timeout, sentinel=str(sentinel), tail=tail)
    (layout.jobs_dir / f"{name}.py").write_text(src, encoding="utf-8")


def _trust(layout: VaultLayout) -> None:
    TrustStore(layout.trust_path).grant(layout.vault_root, layout.jobs_dir)


@pytest.mark.parametrize(
    ("name", "tail", "status"),
    [
        pytest.param("ok", "return 'done'", "success", id="minted-for-the-run-and-revoked-after"),
        pytest.param("boom", "raise ValueError('kaboom')", "failed", id="revoked-when-the-job-fails"),
    ],
)
def test_lease_is_minted_for_the_run_and_revoked_after(tmp_path: Path, name: str, tail: str, status: str) -> None:
    layout = _layout(tmp_path)
    sentinel = tmp_path / "token.txt"
    _write_job(layout, name, tail=tail, sentinel=sentinel)
    _trust(layout)
    leases = LeaseRegistry()
    handed: list[str] = []

    def execute(record: JobRecord, name: str, env: dict[str, str], *, args: dict[str, object] | None = None) -> JobRunResult:
        token = env["A2KAY_SPOKE_TOKEN"]
        assert leases.resolve(token) is not None
        handed.append(token)
        return JobRunResult(name=name, status=status, duration_ms=0)

    result = JobSpawner(layout, leases, execute=execute).run(name, spoke_url="http://spoke/mcp/")

    assert result.status == status, result.error
    assert len(handed) == 1, "the executor receives exactly one live lease"
    assert leases.resolve(handed[0]) is None


class _RecordingRegistry(LeaseRegistry):
    def __init__(self) -> None:
        super().__init__()
        self.minted: list[str] = []
        self.claims: list[Mapping[str, object]] = []

    @override
    def mint(self, *, scopes: Iterable[str], subject: str, claims: Mapping[str, object] | None = None) -> str:
        token = super().mint(scopes=scopes, subject=subject, claims=claims)
        self.minted.append(token)
        self.claims.append(dict(claims or {}))
        return token


def test_each_run_gets_its_own_run_id_on_its_lease(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    _write_job(layout, "ok", tail="return 'done'", sentinel=tmp_path / "token.txt")
    _trust(layout)
    leases = _RecordingRegistry()

    def execute(record: JobRecord, name: str, env: dict[str, str], *, args: dict[str, object] | None = None) -> JobRunResult:
        return JobRunResult(name=name, status="success", duration_ms=0)

    spawner = JobSpawner(layout, leases, execute=execute)

    spawner.run("ok", spoke_url="http://spoke/mcp/")
    spawner.run("ok", spoke_url="http://spoke/mcp/")

    runs = [c.get("run_id") for c in leases.claims]
    assert all(isinstance(r, str) and r for r in runs)
    assert len(set(runs)) == 2


@pytest.mark.parametrize(
    "capability", [(False, None, False), (True, "openai-compatible", False), (True, "codex-cli", True), (True, None, True)]
)
@pytest.mark.parametrize("setting", ["off", "records"])
def test_lease_records_model_capability(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capability: tuple[bool, str | None, bool], setting: str
) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MERGE", setting)
    needs, provider, paid = capability
    layout = _layout(tmp_path)
    layout.jobs_dir.mkdir(parents=True)
    meta = {"name": "probe", "needs": ["llm"] if needs else [], "llm_provider": provider}
    (layout.jobs_dir / "probe.py").write_text(f"__a2kay_job__ = {meta!r}\ndef run(ctx): return None\n")
    _trust(layout)
    leases = _RecordingRegistry()

    def execute(record: JobRecord, name: str, env: dict[str, str], *, args: dict[str, object] | None = None) -> JobRunResult:
        return JobRunResult(name=name, status="success", duration_ms=0)

    JobSpawner(layout, leases, execute=execute).run("probe", spoke_url="http://spoke/mcp/")
    if setting == "records":
        assert leases.claims[0]["job_paid"] is paid
    else:
        assert "job_paid" not in leases.claims[0]


def test_lease_is_revoked_when_the_job_times_out(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    sentinel = tmp_path / "token.txt"
    _write_job(layout, "slow", tail="import time; time.sleep(30)", timeout=1, sentinel=sentinel)
    _trust(layout)
    leases = _RecordingRegistry()

    def execute(record: JobRecord, name: str, env: dict[str, str], *, args: dict[str, object] | None = None) -> JobRunResult:
        assert leases.resolve(env["A2KAY_SPOKE_TOKEN"]) is not None
        return JobRunResult(name=name, status="timed-out", duration_ms=1000)

    result = JobSpawner(layout, leases, execute=execute).run("slow", spoke_url="http://spoke/mcp/")

    assert result.status == "timed-out"
    assert len(leases.minted) == 1, "the spawner mints exactly one lease per run"
    assert leases.resolve(leases.minted[0]) is None
    fresh = leases.mint(scopes={"jobs"}, subject="job:next")
    assert leases.resolve(fresh) is not None


def test_untrusted_vault_is_refused_before_minting_or_spawning(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    sentinel = tmp_path / "token.txt"
    _write_job(layout, "ok", tail="return 'done'", sentinel=sentinel)
    leases = LeaseRegistry()

    with pytest.raises(TrustRequiredError):
        JobSpawner(layout, leases).run("ok", spoke_url="http://spoke/mcp/")

    assert not sentinel.exists()
