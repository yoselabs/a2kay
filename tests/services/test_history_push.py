"""Push-only remote: push soon after a commit, never pull, classify failures (D11, D16, D18)."""

from __future__ import annotations

import asyncio
import contextlib
import subprocess
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import TYPE_CHECKING

from a2kay.services.history_push import HistoryPusher, make_history_push_service, read_status

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout


def _commit(repo: Path, name: str, text: str = "x\n") -> str:
    (repo / name).write_text(text, encoding="utf-8")
    _git(repo, "add", name)
    _git(repo, "-c", "user.name=a2kay", "-c", "user.email=a@example.invalid", "commit", "-qm", f"write {name}")
    return _git(repo, "rev-parse", "HEAD").strip()


def _setup(tmp_path: Path) -> tuple[Path, Path]:
    remote = tmp_path / "remote.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    vault = tmp_path / "vault"
    vault.mkdir()
    _git(vault, "init", "-q", "-b", "main")
    _commit(vault, "seed.md")
    _git(vault, "remote", "add", "origin", str(remote))
    _git(vault, "push", "-q", "-u", "origin", "main")
    return vault, remote


class _Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 9, 29, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


def _pusher(vault: Path, tmp_path: Path, clock: _Clock, *, mode: str = "auto") -> HistoryPusher:
    return HistoryPusher(vault, instance="box", status_path=tmp_path / "history-status.json", mode=mode, clock=clock)


def _remote_head(remote: Path, ref: str = "main") -> str:
    return _git(remote, "rev-parse", ref).strip()


def test_push_now_sends_new_commits(tmp_path: Path) -> None:
    vault, remote = _setup(tmp_path)
    sha = _commit(vault, "a.md")
    pusher = _pusher(vault, tmp_path, _Clock())

    status = pusher.push_now()

    assert status.state == "ok"
    assert _remote_head(remote) == sha
    assert read_status(tmp_path / "history-status.json").state == "ok"


def test_a_vault_with_no_upstream_commits_locally_and_says_so(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    _git(vault, "init", "-q", "-b", "main")
    _commit(vault, "a.md")
    assert _pusher(vault, tmp_path, _Clock()).push_now().state == "no_remote"


def test_remote_off_contacts_nothing(tmp_path: Path) -> None:
    vault, remote = _setup(tmp_path)
    before = _remote_head(remote)
    _commit(vault, "a.md")
    remote.rename(tmp_path / "moved.git")  # any contact would now fail loudly

    status = _pusher(vault, tmp_path, _Clock(), mode="off").push_now()

    assert status.state == "off"
    assert status.alerts == ()
    assert _git(tmp_path / "moved.git", "rev-parse", "main").strip() == before


def test_a_diverged_branch_is_parked_on_a_backup_ref_not_forced(tmp_path: Path) -> None:
    vault, remote = _setup(tmp_path)
    other = tmp_path / "other"
    _git(tmp_path, "clone", "-q", str(remote), str(other))
    theirs = _commit(other, "b.md")
    _git(other, "push", "-q")
    ours = _commit(vault, "a.md")
    clock = _Clock()

    status = _pusher(vault, tmp_path, clock).push_now()

    assert status.state == "diverged"
    assert "diverged" in status.alerts
    assert _remote_head(remote) == theirs
    assert _remote_head(remote, "a2kay/diverged/box/20260929-0900") == ours
    assert (vault / "b.md").exists() is False
    assert _git(vault, "rev-parse", "HEAD").strip() == ours


def test_a_clone_whose_upstream_is_ahead_is_diverged_before_it_commits(tmp_path: Path) -> None:
    vault, remote = _setup(tmp_path)
    other = tmp_path / "other"
    _git(tmp_path, "clone", "-q", str(remote), str(other))
    _commit(other, "b.md")
    _git(other, "push", "-q")

    status = _pusher(vault, tmp_path, _Clock()).check_at_start()

    assert status.state == "diverged"
    assert _git(vault, "status", "--porcelain") == ""
    assert not (vault / "b.md").exists()


def test_a_short_outage_raises_no_alert_a_long_one_does(tmp_path: Path) -> None:
    vault, remote = _setup(tmp_path)
    _commit(vault, "a.md")
    remote.rename(tmp_path / "away.git")
    _git(vault, "remote", "set-url", "origin", "https://127.0.0.1:9/nowhere.git")
    clock = _Clock()
    pusher = _pusher(vault, tmp_path, clock)

    first = pusher.push_now()
    clock.now += timedelta(hours=2)
    later = pusher.push_now()
    clock.now += timedelta(hours=23)
    long_after = pusher.push_now()

    assert first.state == later.state == "offline"
    assert later.alerts == ()
    assert "offline>24h" in long_after.alerts


def test_refused_credentials_alert_at_once_and_stop_retrying(tmp_path: Path) -> None:
    vault, _ = _setup(tmp_path)
    _commit(vault, "a.md")
    pusher = _pusher(vault, tmp_path, _Clock())
    pusher.classify = lambda _stderr: "auth"
    _git(vault, "remote", "set-url", "origin", str(tmp_path / "no-such.git"))

    status = pusher.push_now()

    assert status.state == "auth"
    assert "auth" in status.alerts
    assert pusher.wants_push() is False


def test_the_service_pushes_about_30_seconds_after_the_last_commit(tmp_path: Path) -> None:
    vault, remote = _setup(tmp_path)
    clock = _Clock()
    pusher = _pusher(vault, tmp_path, clock)
    committed_at = clock.now
    service = make_history_push_service(pusher, tick=0.02, commit_time=lambda: committed_at)
    before = _remote_head(remote)
    sha = _commit(vault, "a.md")

    async def run_until(done: Callable[[], bool], *, settle: float = 0.0) -> None:
        task = asyncio.create_task(service(SimpleNamespace(internal_url=None, transport="http")))
        for _ in range(150):
            if done():
                break
            await asyncio.sleep(0.1)
        await asyncio.sleep(settle)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    status_file = tmp_path / "history-status.json"
    asyncio.run(run_until(lambda: read_status(status_file).state == "pending", settle=0.2))
    assert _remote_head(remote) == before
    assert read_status(status_file).state == "pending"

    clock.now += timedelta(seconds=31)
    asyncio.run(run_until(lambda: _remote_head(remote) == sha))
    assert _remote_head(remote) == sha


def test_nothing_the_pusher_does_merges_into_the_tree(tmp_path: Path) -> None:
    vault, remote = _setup(tmp_path)
    other = tmp_path / "other"
    _git(tmp_path, "clone", "-q", str(remote), str(other))
    _commit(other, "b.md")
    _git(other, "push", "-q")
    pusher = _pusher(vault, tmp_path, _Clock())

    pusher.check_at_start()
    pusher.fetch_and_check()
    pusher.push_now()

    assert not (vault / "b.md").exists()
    assert not (vault / ".git" / "MERGE_HEAD").exists()
