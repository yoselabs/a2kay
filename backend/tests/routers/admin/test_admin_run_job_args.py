from __future__ import annotations

import contextlib
import subprocess
from typing import TYPE_CHECKING

import pytest

from a2kay.routers.admin import AdminRouter
from a2kay.services.audit.store import AuditStore
from a2kay.services.jobs.claimed_run import ClaimedRun
from a2kay.services.jobs.claims import InMemoryClaims
from a2kay.services.jobs.protocol import SPOKE_URL_ENV
from a2kay.wire.models import HistorySyncResult
from tests._helpers import run, write_job
from tests._vault import init_and_build
from tests._verbs import verbs_of
from tests.conftest import build_vault

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Mapping, Sequence
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout
    from a2kay.services.graph.store import GraphStore


def _setup(tmp_path: Path) -> tuple[AdminRouter, VaultLayout, GraphStore, AuditStore]:
    v = build_vault(tmp_path)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    audit = AuditStore.open(layout.audit_log)
    admin = AdminRouter(layout=layout, ontology=ontology, graph=graph, audit=audit)
    return admin, layout, graph, audit


def test_run_job_threads_args_standalone(tmp_path: Path) -> None:
    admin, layout, graph, audit = _setup(tmp_path)
    write_job(
        layout,
        "echo",
        "__a2kay_job__ = {'name': 'echo', 'timeout_seconds': 60}\ndef run(ctx, args):\n    return {'title': args.get('title')}\n",
    )
    run(admin.trust_vault())
    graph.close()
    audit.close()
    report = run(admin.run_job(name="echo", args={"title": "hello"}))
    assert report.status == "success", report.error
    assert report.result == {"title": "hello"}


def test_run_job_still_cli_only(tmp_path: Path) -> None:
    c = init_and_build("kay-test", tmp_path / "vault", tmp_path / "config")
    for d in verbs_of(c, c.admin_router):
        if d.name.endswith("run_job"):
            assert "mcp" not in d.expose, "run_job must not be on the MCP agent surface"
            assert "api" not in d.expose, "run_job must not be on the HTTP API surface"
            return
    msg = "run_job verb not found"
    raise AssertionError(msg)


@pytest.mark.parametrize("name", ["read-the-call", "write-call-minutes", "adopt-inbox", "file-asks"])
@pytest.mark.parametrize("path", ["standalone", "loopback"])
@pytest.mark.parametrize("claim", [True, False])
def test_job_syncs_around_both_manual_paths_when_claimed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, path: str, claim: bool
) -> None:
    c = init_and_build("kay-test", tmp_path / "vault", tmp_path / "config")
    admin = c.admin_router
    write_job(c.layout, name, f"__a2kay_job__ = {{'name': {name!r}, 'claim': {claim!r}}}\ndef run(ctx):\n    return 1\n")
    run(admin.trust_vault())
    events: list[str] = []

    async def sync() -> HistorySyncResult:
        events.append("sync")
        return HistorySyncResult(state="ok", pushed=True)

    admin.job_flow = ClaimedRun(claims=InMemoryClaims(), sync=sync, registry_path=c.layout.registry_path)

    def job_process(argv: Sequence[str], *, env: Mapping[str, str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        assert list(argv[1:3]) == ["-m", "a2kay.jobsdk"]
        assert bool(env.get(SPOKE_URL_ENV)) == (path == "loopback")
        events.append("run")
        return subprocess.CompletedProcess(list(argv), 0, '__ANY_PROC_RESULT__ {"status": "success", "result": 1}\n', "")

    @contextlib.asynccontextmanager
    async def spoke() -> AsyncGenerator[str]:
        yield "http://spoke/mcp/"

    monkeypatch.setattr(subprocess, "run", job_process)
    admin.job_spoke = spoke if path == "loopback" else None
    assert run(admin.run_job(name=name)).status == "success"
    assert events == (["sync", "run", "sync"] if claim else ["run"])
