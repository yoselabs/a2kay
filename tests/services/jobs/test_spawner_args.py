"""JobSpawner threads args to the loopback job over stdin (jobs-on-demand-args).

``JobSpawner.run(name, args=...)`` forwards the arguments into
``execute_job_subprocess`` unchanged, so the job receives them over stdin. Lease
mint-before / revoke-on-exit is untouched.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.layout import VaultLayout
from a2kay.core.leases import LeaseRegistry
from a2kay.services.jobs.spawner import JobSpawner
from a2kay.services.jobs.trust import TrustStore

if TYPE_CHECKING:
    from pathlib import Path


def _layout(tmp_path: Path) -> VaultLayout:
    return VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")


def _write_job(layout: VaultLayout, name: str, src: str) -> None:
    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    (layout.jobs_dir / f"{name}.py").write_text(src, encoding="utf-8")


def _trust(layout: VaultLayout) -> None:
    TrustStore(layout.trust_path).grant(layout.vault_root, layout.jobs_dir)


def test_spawner_delivers_args_to_the_job_over_stdin(tmp_path: Path) -> None:
    # The job reads its args and echoes them; no ctx call, so the lazy spoke
    # client never connects (mirrors the other spawner tests).
    layout = _layout(tmp_path)
    _write_job(
        layout,
        "echo",
        "__a2kay_job__ = {'name': 'echo', 'timeout_seconds': 60}\ndef run(ctx, args):\n    return {'got': args}\n",
    )
    _trust(layout)
    leases = LeaseRegistry()

    result = JobSpawner(layout, leases).run("echo", spoke_url="http://spoke/mcp/", args={"path": "raw/x.pdf"})

    assert result.status == "success", result.error
    assert result.result == {"got": {"path": "raw/x.pdf"}}


def test_lease_still_revoked_on_exit_with_args(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    sentinel = tmp_path / "token.txt"
    _write_job(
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

    result = JobSpawner(layout, leases).run("cap", spoke_url="http://spoke/mcp/", args={"k": 1})

    assert result.status == "success", result.error
    handed = sentinel.read_text().strip()
    assert handed  # the lease reached the child
    assert leases.resolve(handed) is None  # revoked on exit
