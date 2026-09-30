"""The operator's history verbs: status, push, sync — CLI only (server-owned-history D12, D36)."""

from __future__ import annotations

import asyncio
import contextlib
import json
import subprocess
import sys
import threading
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

from a2kay.app import init_vault
from a2kay.routers._base import VERB_MARKER_ATTR
from a2kay.services.history_sync import history_sync_for, make_history_sync_service
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout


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


def run(coro: Any) -> Any:
    return asyncio.run(coro)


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
    run(c.entity_router.create(type_="note", slug="acme", frontmatter={"title": "Acme"}))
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
    run(c.entity_router.create(type_="note", slug="acme", frontmatter={"title": "Acme"}))

    result = run(c.admin_router.sync())

    assert result.state == "ok"
    assert result.merge == "merged"
    assert result.pushed is True
    vault = c.layout.vault_root
    assert (vault / "Notes" / "fabrikam.md").exists()
    assert c.graph.get_node("kay://entity/note/fabrikam") is not None
    assert _git(remote, "rev-parse", "main").strip() == _git(vault, "rev-parse", "HEAD").strip()


def _where(tmp_path: Path, instance: str) -> list[str]:
    return ["--instance", instance, "--vault", str(tmp_path / "vault"), "--config", str(tmp_path / "config")]


def _cli(tmp_path: Path, instance: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "a2kay", *args, *_where(tmp_path, instance)],
        capture_output=True,
        text=True,
        check=False,
    )


def test_a2kay_sync_with_a_server_running_asks_the_server(tmp_path: Path) -> None:
    # `c` is the running server: its open stores hold the vault, so the CLI cannot open it.
    c, remote = _vault_with_remote(tmp_path, "hist-sync-served")
    other = _other_clone(tmp_path, remote)
    (other / "Notes").mkdir(exist_ok=True)
    (other / "Notes" / "fabrikam.md").write_text("---\ntype: note\ntitle: Fabrikam\n---\n", encoding="utf-8")
    _commit_all(other, "laptop note")
    _git(other, "push", "-q")
    engine = history_sync_for(c.layout, scope=c.write_scope, history=c.history, reindex=c.admin_router.reconcile)
    service = make_history_sync_service(engine, request_path=c.layout.sync_request_path, tick=0.05)
    loop = asyncio.new_event_loop()
    task = loop.create_task(service(SimpleNamespace(internal_url=None, transport="http")))

    def serve() -> None:
        with contextlib.suppress(asyncio.CancelledError):
            loop.run_until_complete(task)

    server = threading.Thread(target=serve, daemon=True)
    server.start()
    try:
        done = _cli(tmp_path, "hist-sync-served", "sync")
    finally:
        loop.call_soon_threadsafe(task.cancel)
        server.join(timeout=10)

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


def test_the_history_verbs_are_on_no_network_surface(tmp_path: Path) -> None:
    c, _ = _vault_with_remote(tmp_path, "hist-surfaces")
    for verb in (c.admin_router.history_status, c.admin_router.history_push, c.admin_router.sync):
        marker = getattr(verb, VERB_MARKER_ATTR)
        assert tuple(marker.expose) == ("cli",)
