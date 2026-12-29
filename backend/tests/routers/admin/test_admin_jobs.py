from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from git_porcelain.testing import git

from a2kay.routers.admin import AdminRouter
from a2kay.services.audit.store import AuditStore
from a2kay.services.jobs.trust import TrustStore
from tests._helpers import run, write_job
from tests._vault import init_and_build
from tests._verbs import verbs_of
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout
    from a2kay.services.graph.store import GraphStore


def _setup(tmp_path: Path) -> tuple[AdminRouter, VaultLayout, GraphStore, AuditStore]:
    v = build_vault(tmp_path)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    audit = AuditStore.open(layout.audit_log)
    admin = AdminRouter(layout=layout, ontology=ontology, graph=graph, audit=audit)
    return admin, layout, graph, audit


def test_list_jobs_reports_valid_and_invalid(tmp_path: Path) -> None:
    admin, layout, _g, _a = _setup(tmp_path)
    write_job(layout, "good", "__a2kay_job__ = {'name': 'good', 'needs': ['llm']}\ndef run(ctx):\n    return 1\n")
    write_job(layout, "bad", "def run(ctx):\n    return 1\n")
    out = {j.name: j for j in run(admin.list_jobs())}
    assert out["good"].valid is True
    assert out["good"].needs == ["llm"]
    assert out["bad"].valid is False


def test_trust_and_untrust_toggle(tmp_path: Path) -> None:
    admin, layout, _g, _a = _setup(tmp_path)
    write_job(layout, "j", "__a2kay_job__ = {'name': 'j'}\ndef run(ctx):\n    return 1\n")
    store = TrustStore(layout.trust_path)
    assert store.is_trusted(layout.vault_root, layout.jobs_dir) is False
    assert run(admin.trust_vault()).trusted is True
    assert store.is_trusted(layout.vault_root, layout.jobs_dir) is True
    assert run(admin.untrust_vault()).trusted is False
    assert store.is_trusted(layout.vault_root, layout.jobs_dir) is False


def test_run_job_happy_path_no_llm_no_provider(tmp_path: Path) -> None:
    admin, layout, graph, audit = _setup(tmp_path)
    write_job(
        layout,
        "mk",
        "__a2kay_job__ = {'name': 'mk', 'timeout_seconds': 60}\n"
        "def run(ctx):\n"
        "    r = ctx.create(type_='project', id_='7', title='J', body='Made by the job.')\n"
        "    return {'ref': r.ref}\n",
    )
    run(admin.trust_vault())
    graph.close()
    audit.close()
    report = run(admin.run_job(name="mk"))
    assert report.status == "success", report.error
    status = run(admin.job_status(name="mk"))
    assert status.found is True
    assert status.status == "success"


def test_job_status_unknown(tmp_path: Path) -> None:
    admin, _layout, _g, _a = _setup(tmp_path)
    out = run(admin.job_status(name="never-run"))
    assert out.found is False


@pytest.mark.parametrize("setting", [None, "off", "Records", "records ", "records"])
def test_claimed_job_touches_remote_claim_refs_only_in_records_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, setting: str | None
) -> None:
    if setting is None:
        monkeypatch.delenv("A2KAY_SYNC_MERGE", raising=False)
    else:
        monkeypatch.setenv("A2KAY_SYNC_MERGE", setting)
    monkeypatch.delenv("A2KAY_HISTORY_REMOTE", raising=False)
    admin, layout, graph, audit = _setup(tmp_path)
    vault = layout.vault_root
    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "--bare", "-b", "main", str(remote))
    git(vault, "init", "-b", "main")
    git(vault, "commit", "--allow-empty", "-m", "seed")
    git(vault, "remote", "add", "origin", str(remote))
    git(vault, "push", "-u", "origin", "main")
    hook = remote / "hooks" / "update"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text('#!/bin/sh\nprintf "%s\\n" "$1" >> "$(dirname "$0")/seen-refs"\n')
    hook.chmod(0o755)
    git(remote, "config", "core.hooksPath", str(hook.parent))
    write_job(layout, "probe", "__a2kay_job__ = {'name': 'probe', 'claim': True}\ndef run(ctx): return 1\n")
    run(admin.trust_vault())
    graph.close()
    audit.close()

    report = run(admin.run_job(name="probe"))

    assert report.status == "success", report.error
    seen = remote / "hooks" / "seen-refs"
    touched = seen.read_text() if seen.exists() else ""
    assert ("refs/a2kay/claims/probe" in touched) is (setting == "records")
    assert git(vault, "ls-remote", "origin", "refs/a2kay/claims/*") == ""


def test_job_verbs_are_cli_only(tmp_path: Path) -> None:
    c = init_and_build("kay-test", tmp_path / "vault", tmp_path / "config")
    job_verbs = {"list_jobs", "run_job", "job_status", "trust_vault", "untrust_vault"}
    by_name = {d.name: d for d in verbs_of(c, c.admin_router)}
    for verb in job_verbs:
        d = by_name[f"admin_{verb}"]
        assert "mcp" not in d.expose, f"{d.name} must not be on the MCP agent surface"
        if verb in {"list_jobs", "job_status"}:
            assert "api" in d.expose, f"{d.name} is a read the owner API serves"
        else:
            assert "api" not in d.expose, f"{d.name} must not be on the HTTP API surface"
