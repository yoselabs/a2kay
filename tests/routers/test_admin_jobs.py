"""AdminRouter job verbs — CLI-only, delegating to the jobs services (a2kay-jobs)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from a2kay.app import build_components
from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.routers.admin import AdminRouter
from a2kay.services.audit_store import AuditStore
from a2kay.services.graph_store import GraphStore
from a2kay.services.jobs.trust import TrustStore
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


def test_list_jobs_reports_valid_and_invalid(tmp_path: Path) -> None:
    admin, layout, _g, _a = _setup(tmp_path)
    _write_job(layout, "good", "__a2kay_job__ = {'name': 'good', 'needs': ['llm']}\ndef run(ctx):\n    return 1\n")
    _write_job(layout, "bad", "def run(ctx):\n    return 1\n")  # no metadata
    out = {j.name: j for j in _run(admin.list_jobs())}
    assert out["good"].valid is True
    assert out["good"].needs == ["llm"]
    assert out["bad"].valid is False


def test_trust_and_untrust_toggle(tmp_path: Path) -> None:
    admin, layout, _g, _a = _setup(tmp_path)
    _write_job(layout, "j", "__a2kay_job__ = {'name': 'j'}\ndef run(ctx):\n    return 1\n")
    store = TrustStore(layout.trust_path)
    assert store.is_trusted(layout.vault_root, layout.jobs_dir) is False
    assert _run(admin.trust_vault()).trusted is True
    assert store.is_trusted(layout.vault_root, layout.jobs_dir) is True
    assert _run(admin.untrust_vault()).trusted is False
    assert store.is_trusted(layout.vault_root, layout.jobs_dir) is False


def test_run_job_happy_path_no_llm_no_provider(tmp_path: Path) -> None:
    admin, layout, graph, audit = _setup(tmp_path)
    _write_job(
        layout,
        "mk",
        "__a2kay_job__ = {'name': 'mk', 'timeout_seconds': 60}\n"
        "def run(ctx):\n"
        "    r = ctx.create(type_='project', id_='7', slug='j', frontmatter={'title': 'J'})\n"
        "    return {'uri': r.uri}\n",
    )
    _run(admin.trust_vault())
    # Release the parent's DuckDB handles so the job subprocess can open them (single-writer).
    graph.close()
    audit.close()
    report = _run(admin.run_job(name="mk"))
    assert report.status == "success", report.error
    status = _run(admin.job_status(name="mk"))
    assert status.found is True
    assert status.status == "success"


def test_job_status_unknown(tmp_path: Path) -> None:
    admin, _layout, _g, _a = _setup(tmp_path)
    out = _run(admin.job_status(name="never-run"))
    assert out.found is False


def test_job_verbs_are_cli_only(tmp_path: Path) -> None:
    # CLI-only (a2kit 0.43 surfaces=("cli",)): an agent can't trigger
    # run_job/trust_vault over MCP, and a remote caller can't over the HTTP API.
    c = build_components("kay-test", tmp_path / "vault", tmp_path / "config")
    job_verbs = {"list_jobs", "run_job", "job_status", "trust_vault", "untrust_vault"}
    by_name = {d.name: d for d in derive_descriptors(c.admin_router)}
    for verb in job_verbs:
        d = by_name[f"admin_{verb}"]
        assert "mcp" not in d.expose, f"{d.name} must not be on the MCP agent surface"
        assert "api" not in d.expose, f"{d.name} must not be on the HTTP API surface"
