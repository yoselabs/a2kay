from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING

import pytest

from a2kay.routers.admin import AdminRouter
from a2kay.services.audit.store import AuditStore
from a2kay.services.jobs.history import JobRunResult, RunHistoryStore
from a2kay.services.jobs.protocol import SPOKE_TOKEN_ENV, SPOKE_URL_ENV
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
    from a2kay.services.jobs.manifest import JobRecord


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
@pytest.mark.parametrize("scoped", [True, False])
def test_job_syncs_around_both_manual_paths_when_claimed(tmp_path: Path, name: str, path: str, claim: bool, scoped: bool) -> None:
    c = init_and_build("kay-test", tmp_path / "vault", tmp_path / "config")
    write_job(c.layout, name, f"__a2kay_job__ = {{'name': {name!r}, 'claim': {claim!r}}}\ndef run(ctx):\n    return 1\n")
    events: list[str] = []
    args: dict[str, object] = {"node_uris": ["kay://entity/project/harbor"]} if scoped else {"title": "hello"}

    async def sync() -> HistorySyncResult:
        events.append("sync")
        return HistorySyncResult(state="ok", pushed=True)

    def execute(record: JobRecord, name: str, env: dict[str, str], *, args: dict[str, object] | None = None) -> JobRunResult:
        assert record.meta is not None
        assert record.meta.name == name
        assert args == ({"node_uris": ["kay://entity/project/harbor"]} if scoped else {"title": "hello"})
        if path == "loopback":
            assert env[SPOKE_URL_ENV] == "http://spoke/mcp/"
            assert env[SPOKE_TOKEN_ENV]
        else:
            assert SPOKE_URL_ENV not in env
            assert SPOKE_TOKEN_ENV not in env
        events.append("run")
        return JobRunResult(name=name, status="success", duration_ms=1)

    @contextlib.asynccontextmanager
    async def spoke() -> AsyncGenerator[str]:
        yield "http://spoke/mcp/"

    admin = AdminRouter(layout=c.layout, ontology=c.ontology, graph=c.graph, leases=c.leases, job_sync=sync, job_execute=execute)
    run(admin.trust_vault())
    admin.job_spoke = spoke if path == "loopback" else None
    assert run(admin.run_job(name=name, args=args)).status == "success"
    assert events == (["sync", "run", "sync"] if claim else ["run"])
    assert run(admin.job_status(name=name)).status == "success"
    with RunHistoryStore.open(c.layout.runs_db) as history:
        assert (history.last_full_run_at(name) is None) == scoped
