from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.vault.layout import VaultLayout
from a2kay.core.writes.leases import LeaseRegistry
from a2kay.services.jobs.history import JobRunResult
from a2kay.services.jobs.spawner import JobSpawner
from a2kay.services.jobs.trust import TrustStore
from tests._helpers import write_job

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.services.jobs.manifest import JobRecord


def _layout(tmp_path: Path) -> VaultLayout:
    return VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")


def _trust(layout: VaultLayout) -> None:
    TrustStore(layout.trust_path).grant(layout.vault_root, layout.jobs_dir)


def test_spawner_forwards_args_to_the_executor(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    write_job(
        layout,
        "echo",
        "__a2kay_job__ = {'name': 'echo', 'timeout_seconds': 60}\ndef run(ctx, args):\n    return {'got': args}\n",
    )
    _trust(layout)
    leases = LeaseRegistry()

    def execute(record: JobRecord, name: str, env: dict[str, str], *, args: dict[str, object] | None = None) -> JobRunResult:
        return JobRunResult(name=name, status="success", duration_ms=0, result={"got": args})

    result = JobSpawner(layout, leases, execute=execute).run("echo", spoke_url="http://spoke/mcp/", args={"path": "raw/x.pdf"})

    assert result.status == "success", result.error
    assert result.result == {"got": {"path": "raw/x.pdf"}}


def test_lease_still_revoked_on_exit_with_args(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    sentinel = tmp_path / "token.txt"
    write_job(
        layout,
        "cap",
        "import os\n"
        "from pathlib import Path\n"
        "__a2kay_job__ = {'name': 'cap', 'timeout_seconds': 60}\n"
        "def run(ctx, args):\n"
        f"    Path({str(sentinel)!r}).write_text(os.environ.get('A2KAY_SPOKE_TOKEN', ''))\n"
        "    return args\n",
    )
    _trust(layout)
    leases = LeaseRegistry()
    handed: list[str] = []

    def execute(record: JobRecord, name: str, env: dict[str, str], *, args: dict[str, object] | None = None) -> JobRunResult:
        token = env["A2KAY_SPOKE_TOKEN"]
        assert leases.resolve(token) is not None
        handed.append(token)
        return JobRunResult(name=name, status="success", duration_ms=0, result=args)

    result = JobSpawner(layout, leases, execute=execute).run("cap", spoke_url="http://spoke/mcp/", args={"k": 1})

    assert result.status == "success", result.error
    assert result.result == {"k": 1}
    assert len(handed) == 1
    assert leases.resolve(handed[0]) is None
