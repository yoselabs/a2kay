from __future__ import annotations

import asyncio
import json
import threading
from typing import TYPE_CHECKING

import pytest
from git_porcelain.testing import git as _git

from a2kay.app import init_vault
from a2kay.serve import serve_cli_endpoint
from a2kay.services.jobs.claimed_run import ClaimedRun
from a2kay.services.jobs.claims import Claim, InMemoryClaims, SyncPointUnreachableError
from a2kay.services.jobs.history import JobRunResult
from a2kay.services.jobs.manifest import JobMeta
from tests._cli import CliRun, run_cli
from tests._helpers import run
from tests._vault import init_and_build
from tests._verbs import verbs_of

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components


def _commit_all(repo: Path, message: str) -> None:
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.name=S", "-c", "user.email=s@example.com", "commit", "-qm", message)


def _vault_with_remote(tmp_path: Path, name: str) -> tuple[Components, Path]:
    remote = tmp_path / "remote.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    vault = tmp_path / "vault"
    vault.mkdir()
    _git(vault, "init", "-q", "-b", "main")
    c = init_and_build(name, vault_root=vault, config_root=tmp_path / "config")
    _commit_all(vault, "bootstrap")
    _git(vault, "remote", "add", "origin", str(remote))
    _git(vault, "push", "-q", "-u", "origin", "main")
    return c, remote


def _other_clone(tmp_path: Path, remote: Path) -> Path:
    other = tmp_path / "other"
    _git(tmp_path, "clone", "-q", str(remote), str(other))
    return other


def test_status_reports_state_and_what_is_not_committed_by_reason(tmp_path: Path) -> None:
    c, _ = _vault_with_remote(tmp_path, "hist-status")
    vault = c.layout.vault_root
    (vault / "scratch.txt").write_text("todo\n", encoding="utf-8")
    (vault / "call.m4a").write_bytes(b"\1" * (2 * 1024 * 1024))
    (vault / ".env").write_text("X=1\n", encoding="utf-8")

    status = run(c.admin_router.history_status())

    assert status.history.tracked is True
    assert status.history.remote is True
    assert status.pending.untracked == ["scratch.txt"]
    assert status.pending.too_large == ["call.m4a"]
    assert status.pending.refused == [".env"]


def test_push_runs_one_attempt_now(tmp_path: Path) -> None:
    c, remote = _vault_with_remote(tmp_path, "hist-push")
    run(c.entity_router.create(type_="note", title="Acme"))
    local = _git(c.layout.vault_root, "rev-parse", "HEAD").strip()

    result = run(c.admin_router.history_push())

    assert result.state == "ok"
    assert _git(remote, "rev-parse", "main").strip() == local


def test_sync_merges_the_remote_reindexes_and_pushes(tmp_path: Path) -> None:
    c, remote = _vault_with_remote(tmp_path, "hist-sync")
    other = _other_clone(tmp_path, remote)
    (other / "Notes").mkdir(exist_ok=True)
    (other / "Notes" / "fabrikam.md").write_text("---\ntype: note\ntitle: Fabrikam\n---\nFrom the laptop.\n", encoding="utf-8")
    _commit_all(other, "laptop note")
    _git(other, "push", "-q")
    run(c.entity_router.create(type_="note", title="Acme"))

    result = run(c.admin_router.sync())

    assert result.state == "ok"
    assert result.merge == "merged"
    assert result.pushed is True
    vault = c.layout.vault_root
    assert (vault / "Notes" / "fabrikam.md").exists()
    assert c.graph.get_node("kay://entity/note/fabrikam") is not None
    assert _git(remote, "rev-parse", "main").strip() == _git(vault, "rev-parse", "HEAD").strip()


@pytest.mark.parametrize("setting", ["off", "records"])
@pytest.mark.parametrize("job_sync", [False, True])
def test_history_sync_refreshes_claims_once_per_sync_only_in_records_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, setting: str, job_sync: bool
) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MERGE", setting)
    c, _ = _vault_with_remote(tmp_path, "kay-demo")
    refresh: list[bool] = []

    async def refreshed() -> None:
        refresh.append(True)

    async def execute() -> JobRunResult:
        return JobRunResult(name="digest", status="success", duration_ms=0)

    monkeypatch.setattr(c.admin_router.job_flow, "refresh_claims", refreshed)
    try:
        if job_sync:
            assert run(c.admin_router.job_flow.run(JobMeta(name="digest"), execute)).status == "success"
        else:
            assert run(c.admin_router.history_sync.sync()).state == "ok"
        assert len(refresh) == ((2 if job_sync else 1) if setting == "records" else 0)
    finally:
        c.close()


@pytest.mark.parametrize("provider", ["claude-code-cli", "codex-cli"])
def test_ordinary_sync_remembers_claim_before_first_job_attempt_and_outage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, provider: str
) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MERGE", "records")
    c, _ = _vault_with_remote(tmp_path, "kay-demo")
    clock = [0.0]
    offline = [False]
    claims = InMemoryClaims()
    run(claims.take("file-asks", "island"))
    flow = ClaimedRun(
        claims=claims, sync=c.admin_router._sync_jobs, registry_path=tmp_path / "registry.yml", server="harbor", clock=lambda: clock[0]
    )
    c.admin_router.job_flow = flow

    async def unreachable(job: str, holder: str) -> Claim:
        assert offline[0]
        msg = "offline"
        raise SyncPointUnreachableError(msg, outage=True)

    async def execute() -> JobRunResult:
        return JobRunResult(name="file-asks", status="success", duration_ms=0)

    try:
        assert run(c.admin_router.history_sync.sync()).state == "ok"
        offline[0] = True
        monkeypatch.setattr(claims, "take", unreachable)
        meta = JobMeta(name="file-asks", needs=("llm",), llm_provider=provider, timeout_seconds=900)
        for seconds in (30, 630, 1199):
            clock[0] = seconds
            assert run(flow.run(meta, execute)).error == "held by server island"
        clock[0] = 1200
        assert run(flow.run(meta, execute)).status == "success"
    finally:
        c.close()


def _where(tmp_path: Path, instance: str) -> list[str]:
    return ["--instance", instance, "--vault", str(tmp_path / "vault"), "--config", str(tmp_path / "config")]


def _cli(tmp_path: Path, instance: str, *args: str) -> CliRun:
    return run_cli(*args, *_where(tmp_path, instance))


def test_a2kay_sync_with_a_server_running_asks_the_server(tmp_path: Path) -> None:
    c, remote = _vault_with_remote(tmp_path, "hist-sync-served")
    other = _other_clone(tmp_path, remote)
    (other / "Notes").mkdir(exist_ok=True)
    (other / "Notes" / "fabrikam.md").write_text("---\ntype: note\ntitle: Fabrikam\n---\n", encoding="utf-8")
    _commit_all(other, "laptop note")
    _git(other, "push", "-q")
    loop = asyncio.new_event_loop()
    stop = asyncio.Event()

    async def endpoint() -> None:
        async with serve_cli_endpoint(c):
            await stop.wait()

    server = threading.Thread(target=loop.run_until_complete, args=(endpoint(),), daemon=True)
    server.start()
    try:
        done = _cli(tmp_path, "hist-sync-served", "sync")
    finally:
        loop.call_soon_threadsafe(stop.set)
        server.join(timeout=10)
        loop.close()

    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["state"] == "ok"
    assert (c.layout.vault_root / "Notes" / "fabrikam.md").exists()
    assert c.graph.get_node("kay://entity/note/fabrikam") is not None


def test_a2kay_sync_without_a_server_syncs_itself_and_exits_non_zero_on_a_conflict(tmp_path: Path) -> None:
    remote = tmp_path / "remote.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    vault = tmp_path / "vault"
    vault.mkdir()
    _git(vault, "init", "-q", "-b", "main")
    init_vault("hist-sync-cli", vault_root=vault, config_root=tmp_path / "config")
    (vault / "plan.md").write_text("ours\n", encoding="utf-8")
    _commit_all(vault, "seed")
    _git(vault, "remote", "add", "origin", str(remote))
    _git(vault, "push", "-q", "-u", "origin", "main")
    other = _other_clone(tmp_path, remote)
    (other / "plan.md").write_text("theirs\n", encoding="utf-8")
    _commit_all(other, "laptop")
    _git(other, "push", "-q")
    (vault / "plan.md").write_text("mine\n", encoding="utf-8")
    _commit_all(vault, "desk")

    done = _cli(tmp_path, "hist-sync-cli", "sync")

    assert done.returncode == 1
    result = json.loads(done.stdout)
    assert result["state"] == "conflict"
    assert result["conflicted"] == ["plan.md"]
    assert "a2kay sync" in result["hint"]


def test_the_history_verbs_that_write_are_on_no_network_surface(tmp_path: Path) -> None:
    c, _ = _vault_with_remote(tmp_path, "hist-surfaces")
    by_leaf = {v.fn.__name__: v for v in verbs_of(c, c.admin_router)}
    for leaf in ("history_push", "sync"):
        assert by_leaf[leaf].expose == ()
    assert by_leaf["history_status"].read_only
