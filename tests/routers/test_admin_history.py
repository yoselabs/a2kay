"""The operator's history verbs: status, push, resolve — CLI only (server-owned-history D12)."""

from __future__ import annotations

import asyncio
import subprocess
import sys
from typing import TYPE_CHECKING, Any

from a2kay.app import build_components
from a2kay.routers._base import VERB_MARKER_ATTR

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
    c = build_components(name, vault_root=vault, config_root=tmp_path / "config")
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


def test_resolve_rebases_onto_the_remote_reconciles_and_pushes(tmp_path: Path) -> None:
    c, remote = _vault_with_remote(tmp_path, "hist-resolve")
    other = _other_clone(tmp_path, remote)
    (other / "Notes").mkdir(exist_ok=True)
    (other / "Notes" / "fabrikam.md").write_text("---\ntype: note\ntitle: Fabrikam\n---\nFrom the laptop.\n", encoding="utf-8")
    _commit_all(other, "laptop note")
    _git(other, "push", "-q")
    run(c.entity_router.create(type_="note", slug="acme", frontmatter={"title": "Acme"}))

    result = run(c.admin_router.history_resolve())

    assert result.state == "ok"
    assert result.pushed is True
    vault = c.layout.vault_root
    assert (vault / "Notes" / "fabrikam.md").exists()
    assert c.graph.get_node("kay://entity/note/fabrikam") is not None
    assert _git(remote, "rev-parse", "main").strip() == _git(vault, "rev-parse", "HEAD").strip()


def test_resolve_stops_on_a_conflict_and_names_the_files(tmp_path: Path) -> None:
    c, remote = _vault_with_remote(tmp_path, "hist-resolve-conflict")
    run(c.entity_router.create(type_="note", slug="acme", frontmatter={"title": "Acme"}))
    run(c.admin_router.history_push())
    other = _other_clone(tmp_path, remote)
    note = "Notes/acme.md"
    (other / note).write_text((other / note).read_text(encoding="utf-8") + "\nLaptop line.\n", encoding="utf-8")
    _commit_all(other, "laptop edit")
    _git(other, "push", "-q")
    run(c.entity_router.update(type_="note", id_="acme", body="Server line.\n"))

    result = run(c.admin_router.history_resolve())

    assert result.state == "conflict"
    assert result.conflicted == [note]
    assert result.pushed is False
    assert "rebase --continue" in (result.hint or "")


def test_resolve_refuses_while_a_server_owns_the_vault(tmp_path: Path) -> None:
    # `c` stays referenced to the end: its open stores are the running server's lock.
    c, _ = _vault_with_remote(tmp_path, "hist-owned")

    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "a2kay",
            "--instance",
            "hist-owned",
            "--vault",
            str(tmp_path / "vault"),
            "--config",
            str(tmp_path / "config"),
            "admin",
            "history_resolve",
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode != 0
    assert "already serving" in done.stderr
    assert c.graph is not None


def test_the_history_verbs_are_on_no_network_surface(tmp_path: Path) -> None:
    c, _ = _vault_with_remote(tmp_path, "hist-surfaces")
    for verb in (c.admin_router.history_status, c.admin_router.history_push, c.admin_router.history_resolve):
        marker = getattr(verb, VERB_MARKER_ATTR)
        assert tuple(marker.expose) == ("cli",)
