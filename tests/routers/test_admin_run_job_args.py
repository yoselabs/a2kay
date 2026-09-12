"""admin.run_job threads args to the job, and stays CLI-only (jobs-on-demand-args D-4)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from a2kay.app import build_components
from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.routers.admin import AdminRouter
from a2kay.services.audit_store import AuditStore
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.verb_derivation import derive_descriptors

if TYPE_CHECKING:
    from pathlib import Path


def _setup(tmp_path: Path) -> tuple[AdminRouter, VaultLayout, GraphStore, AuditStore]:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    install_bootstrap(layout, pack="k")
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    audit = AuditStore.open(layout.audit_db)
    admin = AdminRouter(layout=layout, ontology=ontology, graph=graph, audit=audit)
    return admin, layout, graph, audit


def _run(coro):
    return asyncio.run(coro)


def _write_job(layout: VaultLayout, name: str, src: str) -> None:
    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    (layout.jobs_dir / f"{name}.py").write_text(src, encoding="utf-8")


def test_run_job_threads_args_standalone(tmp_path: Path) -> None:
    admin, layout, graph, audit = _setup(tmp_path)
    _write_job(
        layout,
        "echo",
        "__a2kay_job__ = {'name': 'echo', 'timeout_seconds': 60}\ndef run(ctx, args):\n    return {'title': args.get('title')}\n",
    )
    _run(admin.trust_vault())
    # Release the parent's DuckDB handles so the job subprocess can open them.
    graph.close()
    audit.close()
    report = _run(admin.run_job(name="echo", args={"title": "hello"}))
    assert report.status == "success", report.error
    assert report.result == {"title": "hello"}


def test_run_job_still_cli_only(tmp_path: Path) -> None:
    c = build_components("kay-test", tmp_path / "vault", tmp_path / "config")
    for d in derive_descriptors(c.admin_router):
        if d.name.endswith("run_job"):
            assert "mcp" not in d.expose, "run_job must not be on the MCP agent surface"
            assert "api" not in d.expose, "run_job must not be on the HTTP API surface"
            return
    msg = "run_job verb not found"
    raise AssertionError(msg)
