from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING

import pytest

from a2kay.routers.admin import AdminRouter
from a2kay.services.audit.store import AuditStore
from a2kay.services.jobs.history import JobRunResult
from a2kay.wire.models import HistorySyncResult
from tests._helpers import run, write_job
from tests._vault import init_and_build
from tests._verbs import verbs_of
from tests.conftest import build_vault

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator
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

    class Sync:
        async def sync(self, *, finish: bool, fetch_timeout: float) -> HistorySyncResult:
            assert finish is False
            assert fetch_timeout == 15
            events.append("sync")
            return HistorySyncResult(state="ok", pushed=True)

    monkeypatch.setattr(admin, "history_sync", Sync())

    def standalone(*args: object, **kwargs: object) -> JobRunResult:
        assert path == "standalone"
        events.append("run")
        return JobRunResult(name=name, status="success", duration_ms=1)

    async def loopback(*args: object, **kwargs: object) -> JobRunResult:
        assert path == "loopback"
        events.append("run")
        return JobRunResult(name=name, status="success", duration_ms=1)

    @contextlib.asynccontextmanager
    async def spoke() -> AsyncGenerator[str]:
        yield "http://spoke/mcp/"

    monkeypatch.setattr("a2kay.routers.admin_jobs.run_job_svc", standalone)
    monkeypatch.setattr(admin, "_run_job_looped_back", loopback)
    admin.job_spoke = spoke if path == "loopback" else None
    assert run(admin.run_job(name=name)).status == "success"
    assert events == (["sync", "run", "sync"] if claim else ["run"])
