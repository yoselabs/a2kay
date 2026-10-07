"""The server syncs with the remote: push soon after a commit, merge what arrives, lock on a
conflict (server-owned-history D11, D16, D18, D32-D36)."""

from __future__ import annotations

import asyncio
import contextlib
import subprocess
import threading
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import git_porcelain
import pytest

from a2kay.core.typed_errors import VaultLockedError
from a2kay.services import reconciler
from a2kay.services.history import recover_at_boot
from a2kay.services.history_sync import (
    HistorySync,
    MergeLock,
    history_sync_for,
    make_history_sync_service,
    read_status,
    request_sync,
)
from tests._helpers import latest
from tests._vault import init_and_build

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.app import Components


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout


def _commit(repo: Path, name: str, text: str = "x\n") -> str:
    (repo / name).parent.mkdir(parents=True, exist_ok=True)
    (repo / name).write_text(text, encoding="utf-8")
    _git(repo, "add", name)
    _git(repo, "-c", "user.name=S", "-c", "user.email=s@example.com", "commit", "-qm", f"write {name}")
    return _git(repo, "rev-parse", "HEAD").strip()


def _publish(other: Path, name: str, text: str = "x\n") -> str:
    sha = _commit(other, name, text)
    _git(other, "push", "-q")
    return sha


def run(coro: Any) -> Any:
    return asyncio.run(coro)


class _Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 9, 29, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


# --- the engine alone: a bare remote and a plain repository -------------------------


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


def _engine(vault: Path, tmp_path: Path, clock: _Clock, *, mode: str = "auto") -> HistorySync:
    return HistorySync(vault, instance="box", status_path=tmp_path / "history-status.json", mode=mode, clock=clock)


def _remote_head(remote: Path, ref: str = "main") -> str:
    return _git(remote, "rev-parse", ref).strip()


def test_push_now_sends_new_commits(tmp_path: Path) -> None:
    vault, remote = _setup(tmp_path)
    sha = _commit(vault, "a.md")

    status = _engine(vault, tmp_path, _Clock()).push_now()

    assert status.state == "ok"
    assert _remote_head(remote) == sha
    assert read_status(tmp_path / "history-status.json").state == "ok"


def test_a_vault_with_no_upstream_commits_locally_and_says_so(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    _git(vault, "init", "-q", "-b", "main")
    _commit(vault, "a.md")
    engine = _engine(vault, tmp_path, _Clock())
    assert engine.push_now().state == "no_remote"
    assert run(engine.sync()).state == "no_remote"


def test_remote_off_contacts_nothing(tmp_path: Path) -> None:
    vault, remote = _setup(tmp_path)
    before = _remote_head(remote)
    _commit(vault, "a.md")
    remote.rename(tmp_path / "moved.git")  # any contact would now fail loudly
    engine = _engine(vault, tmp_path, _Clock(), mode="off")

    assert engine.push_now().state == "off"
    assert run(engine.sync()).state == "off"
    assert _engine(vault, tmp_path, _Clock(), mode="off").push_now().alerts == ()
    assert _git(tmp_path / "moved.git", "rev-parse", "main").strip() == before


def test_a_short_outage_raises_no_alert_a_long_one_does(tmp_path: Path) -> None:
    vault, remote = _setup(tmp_path)
    _commit(vault, "a.md")
    remote.rename(tmp_path / "away.git")
    _git(vault, "remote", "set-url", "origin", "https://127.0.0.1:9/nowhere.git")
    clock = _Clock()
    engine = _engine(vault, tmp_path, clock)

    first = engine.push_now()
    clock.now += timedelta(hours=2)
    later = engine.push_now()
    clock.now += timedelta(hours=23)
    long_after = engine.push_now()

    assert first.state == later.state == "offline"
    assert later.alerts == ()
    assert "offline>24h" in long_after.alerts


def test_refused_credentials_alert_at_once_and_stop_retrying(tmp_path: Path) -> None:
    vault, _ = _setup(tmp_path)
    _commit(vault, "a.md")
    engine = _engine(vault, tmp_path, _Clock())
    engine.classify = lambda _stderr: "auth"
    _git(vault, "remote", "set-url", "origin", str(tmp_path / "no-such.git"))

    status = engine.push_now()

    assert status.state == "auth"
    assert "auth" in status.alerts
    assert engine.wants_push() is False


def test_a_rejected_push_asks_for_a_sync_and_the_sync_pushes(tmp_path: Path) -> None:
    vault, remote = _setup(tmp_path)
    other = tmp_path / "other"
    _git(tmp_path, "clone", "-q", str(remote), str(other))
    theirs = _publish(other, "b.md")
    _commit(vault, "a.md")
    engine = _engine(vault, tmp_path, _Clock())

    engine.push_now()
    asked_for_sync = engine.needs_sync
    assert asked_for_sync is True

    result = run(engine.sync())

    assert result.state == "ok"
    assert result.merge == "merged"
    assert result.pushed is True
    assert engine.needs_sync is False
    assert _remote_head(remote) == _git(vault, "rev-parse", "HEAD").strip()
    assert _git(vault, "merge-base", "--is-ancestor", theirs, "HEAD") == ""


def test_the_service_pushes_about_30_seconds_after_the_last_commit(tmp_path: Path) -> None:
    vault, remote = _setup(tmp_path)
    clock = _Clock()
    engine = _engine(vault, tmp_path, clock)
    committed_at = clock.now
    service = make_history_sync_service(engine, request_path=tmp_path / "sync-request", tick=0.02, commit_time=lambda: committed_at)
    status_file = tmp_path / "history-status.json"
    seen: dict[str, str] = {}

    async def scenario() -> None:
        task = asyncio.create_task(service(SimpleNamespace(internal_url=None, transport="http")))
        try:
            await _until(lambda: read_status(status_file).synced_at is not None)  # the start-up sync
            seen["before"] = _remote_head(remote)
            seen["sha"] = _commit(vault, "a.md")
            await _until(lambda: read_status(status_file).state == "pending")
            await asyncio.sleep(0.2)
            seen["held"] = _remote_head(remote)
            clock.now += timedelta(seconds=31)
            await _until(lambda: _remote_head(remote) == seen["sha"])
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    asyncio.run(scenario())

    assert seen["held"] == seen["before"]
    assert _remote_head(remote) == seen["sha"]


def _synced_since(status_file: Path, asked: datetime) -> bool:
    synced = read_status(status_file).synced_at
    return synced is not None and datetime.fromisoformat(synced) >= asked


async def _until(done: Callable[[], bool]) -> None:
    for _ in range(150):
        if done():
            return
        await asyncio.sleep(0.1)


def test_the_service_syncs_when_asked_through_the_request_file(tmp_path: Path) -> None:
    vault, remote = _setup(tmp_path)
    other = tmp_path / "other"
    _git(tmp_path, "clone", "-q", str(remote), str(other))
    request = tmp_path / "sync-request"
    status_file = tmp_path / "history-status.json"
    service = make_history_sync_service(_engine(vault, tmp_path, _Clock()), request_path=request, tick=0.02)
    seen: dict[str, datetime] = {}

    async def scenario() -> None:
        task = asyncio.create_task(service(SimpleNamespace(internal_url=None, transport="http")))
        try:
            await _until(lambda: read_status(status_file).synced_at is not None)  # the start-up sync
            _publish(other, "b.md")
            seen["asked"] = request_sync(request)
            await _until(lambda: _synced_since(status_file, seen["asked"]))
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    asyncio.run(scenario())

    assert (vault / "b.md").exists()
    assert not request.exists()
    synced = read_status(status_file).synced_at
    assert synced is not None
    assert datetime.fromisoformat(synced) >= seen["asked"]


def _run_service(service: Any, done: Callable[[], bool], *, settle: float = 0.0) -> None:
    async def scenario() -> None:
        task = asyncio.create_task(service(SimpleNamespace(internal_url=None, transport="http")))
        for _ in range(150):
            if done():
                break
            await asyncio.sleep(0.1)
        await asyncio.sleep(settle)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    asyncio.run(scenario())


# --- the whole vault: components with a remote --------------------------------------


def _vault_with_remote(tmp_path: Path, name: str) -> tuple[Components, Path, Path]:
    remote = tmp_path / "remote.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    vault = tmp_path / "vault"
    vault.mkdir()
    _git(vault, "init", "-q", "-b", "main")
    c = init_and_build(name, vault_root=vault, config_root=tmp_path / "config")
    _git(vault, "add", "-A")
    _git(vault, "-c", "user.name=S", "-c", "user.email=s@example.com", "commit", "-qm", "bootstrap")
    _git(vault, "remote", "add", "origin", str(remote))
    _git(vault, "push", "-q", "-u", "origin", "main")
    other = tmp_path / "other"
    _git(tmp_path, "clone", "-q", str(remote), str(other))
    return c, remote, other


def _sync(c: Components) -> HistorySync:
    return history_sync_for(c.layout, scope=c.write_scope, history=c.history, reindex=c.admin_router.reconcile)


def _note(title: str, body: str = "") -> str:
    return f"---\ntype: note\ntitle: {title}\n---\n{body}"


def _head_trailers(vault: Path) -> str:
    return _git(vault, "show", "-s", "--format=%(trailers:only,unfold)", "HEAD")


def test_work_from_another_machine_fast_forwards_and_is_indexed(tmp_path: Path) -> None:
    c, _, other = _vault_with_remote(tmp_path, "sync-ff")
    _publish(other, "Notes/fabrikam.md", _note("Fabrikam", "From the laptop.\n"))

    result = run(_sync(c).sync())

    vault = c.layout.vault_root
    assert result.state == "ok"
    assert result.merge == "fast_forward"
    assert (vault / "Notes" / "fabrikam.md").exists()
    assert c.graph.get_node("kay://entity/note/fabrikam") is not None
    assert len(_git(vault, "show", "-s", "--format=%P", "HEAD").split()) == 1


def test_both_machines_wrote_different_entities_so_the_sync_merges_and_pushes(tmp_path: Path) -> None:
    c, remote, other = _vault_with_remote(tmp_path, "sync-merge")
    _publish(other, "Notes/fabrikam.md", _note("Fabrikam"))
    run(c.entity_router.create(type_="note", id_="acme", title="Acme"))

    result = run(_sync(c).sync())

    vault = c.layout.vault_root
    assert result.merge == "merged"
    assert result.pushed is True
    assert len(_git(vault, "show", "-s", "--format=%P", "HEAD").split()) == 2
    assert "A2kay-Principal: sync" in _head_trailers(vault)
    assert c.graph.get_node("kay://entity/note/fabrikam") is not None
    assert c.graph.get_node("kay://entity/note/acme") is not None
    assert _remote_head(remote) == _git(vault, "rev-parse", "HEAD").strip()


def test_a_hand_edit_waiting_for_the_watcher_is_committed_before_the_merge(tmp_path: Path) -> None:
    c, _, other = _vault_with_remote(tmp_path, "sync-pending-edit")
    run(c.entity_router.create(type_="note", id_="sam", title="Sam Okoro"))
    run(_sync(c).sync())
    _git(other, "pull", "-q")
    _publish(other, "Notes/fabrikam.md", _note("Fabrikam"))
    sam = c.layout.vault_root / "Notes" / "sam.md"
    sam.write_text(sam.read_text(encoding="utf-8") + "\nEdited in Obsidian.\n", encoding="utf-8")

    result = run(_sync(c).sync())

    vault = c.layout.vault_root
    assert result.merge == "merged"
    assert "Edited in Obsidian." in sam.read_text(encoding="utf-8")
    assert "external edit" in _git(vault, "log", "--format=%s", "-3")
    assert _git(vault, "status", "--porcelain") == ""


def test_a_merge_that_would_overwrite_a_local_file_is_blocked_and_changes_nothing(tmp_path: Path) -> None:
    c, _, other = _vault_with_remote(tmp_path, "sync-blocked")
    _publish(other, "drafts/plan.txt", "theirs\n")
    vault = c.layout.vault_root
    (vault / "drafts").mkdir()
    (vault / "drafts" / "plan.txt").write_text("mine\n", encoding="utf-8")
    before = _git(vault, "rev-parse", "HEAD").strip()

    result = run(_sync(c).sync())

    assert result.state == "blocked"
    assert "blocked" in read_status(c.layout.history_status_path).alerts
    assert result.hint
    assert (vault / "drafts" / "plan.txt").read_text(encoding="utf-8") == "mine\n"
    assert _git(vault, "rev-parse", "HEAD").strip() == before


# --- the conflict lock ---------------------------------------------------------------


def _conflicted(tmp_path: Path, name: str) -> tuple[Components, Path, Path]:
    """A vault whose sync conflicted on Notes/robin.md: both sides changed its body."""
    c, remote, other = _vault_with_remote(tmp_path, name)
    run(c.entity_router.create(type_="note", id_="robin", title="Robin Vale", body="Met at Acme.\n"))
    run(_sync(c).sync())
    _git(other, "pull", "-q")
    note = "Notes/robin.md"
    text = (other / note).read_text(encoding="utf-8").replace("Met at Acme.", "Met at Acme, in Lisbon.")
    _publish(other, note, text)
    run(c.entity_router.update(ref="note/robin", version=latest(c.entity_router, "note/robin"), body="Met at Acme, in Porto.\n"))
    result = run(_sync(c).sync())
    assert result.state == "conflict"
    return c, remote, other


def test_a_conflict_locks_reads_and_writes_and_names_the_file(tmp_path: Path) -> None:
    c, _, _ = _conflicted(tmp_path, "lock-verbs")
    vault = c.layout.vault_root

    assert read_status(c.layout.history_status_path).conflicted == ("Notes/robin.md",)
    assert "<<<<<<<" in (vault / "Notes" / "robin.md").read_text(encoding="utf-8")
    with pytest.raises(VaultLockedError) as read_refused:
        run(c.entity_router.read(ref="note/robin"))
    assert "Notes/robin.md" in str(read_refused.value)
    assert "a2kay sync" in str(read_refused.value)
    with pytest.raises(VaultLockedError):
        run(c.entity_router.create(type_="note", id_="fabrikam", title="Fabrikam"))
    assert run(c.admin_router.health()).history.state == "conflict"


def test_while_locked_history_commits_nothing_and_nothing_is_pushed(tmp_path: Path) -> None:
    c, remote, _ = _conflicted(tmp_path, "lock-history")
    vault = c.layout.vault_root
    before = _git(vault, "rev-parse", "HEAD").strip()
    remote_before = _remote_head(remote)
    (vault / "todo.txt").write_text("call Sam Okoro\n", encoding="utf-8")

    run(recover_at_boot(c.write_scope, c.history))  # a restart while locked
    status = _sync(c).push_now()

    assert _git(vault, "rev-parse", "HEAD").strip() == before
    assert status.state == "conflict"
    assert _remote_head(remote) == remote_before
    assert MergeLock(vault).locked() is True  # a fresh reader — the lock is git's merge, not memory


def test_a_periodic_sync_never_finishes_the_merge_on_its_own(tmp_path: Path) -> None:
    c, _, _ = _conflicted(tmp_path, "lock-periodic")
    note = c.layout.vault_root / "Notes" / "robin.md"
    note.write_text(_note("Robin Vale", "Met at Acme, in Lisbon and Porto.\n"), encoding="utf-8")

    result = run(_sync(c).sync(finish=False))

    assert result.state == "conflict"
    assert MergeLock(c.layout.vault_root).locked() is True


def test_sync_with_a_marker_left_changes_nothing(tmp_path: Path) -> None:
    c, _, _ = _conflicted(tmp_path, "lock-marker-left")
    vault = c.layout.vault_root
    before = (vault / "Notes" / "robin.md").read_text(encoding="utf-8")

    result = run(_sync(c).sync())

    assert result.state == "conflict"
    assert result.conflicted == ["Notes/robin.md"]
    assert "a2kay sync" in (result.hint or "")
    assert (vault / "Notes" / "robin.md").read_text(encoding="utf-8") == before


def test_sync_after_a_hand_fix_finishes_the_merge_and_unlocks(tmp_path: Path) -> None:
    c, remote, _ = _conflicted(tmp_path, "lock-fixed")
    vault = c.layout.vault_root
    note = vault / "Notes" / "robin.md"
    note.write_text(_note("Robin Vale", "Met at Acme, in Lisbon and Porto.\n"), encoding="utf-8")

    result = run(_sync(c).sync())

    assert result.state == "ok"
    assert result.merge == "merged"
    assert result.pushed is True
    assert MergeLock(vault).locked() is False
    assert len(_git(vault, "show", "-s", "--format=%P", "HEAD").split()) == 2
    assert _remote_head(remote) == _git(vault, "rev-parse", "HEAD").strip()
    entity = run(c.entity_router.read(ref="note/robin"))
    assert "Lisbon and Porto" in entity.body
    assert read_status(c.layout.history_status_path).conflicted == ()


def test_aborting_the_merge_with_git_releases_the_lock(tmp_path: Path) -> None:
    c, _, _ = _conflicted(tmp_path, "lock-abort")
    _git(c.layout.vault_root, "merge", "--abort")

    run(c.entity_router.read(ref="note/robin"))


# --- the network runs outside the write scope (unblock-the-loop D2) -------------------


def _held(monkeypatch: pytest.MonkeyPatch, name: str, *, call_through: bool = True) -> tuple[threading.Event, threading.Event]:
    """Hold ``git_porcelain.<name>`` open until released; returns (started, release)."""
    started, release = threading.Event(), threading.Event()
    real = getattr(git_porcelain, name)

    def held(*args: Any, **kwargs: Any) -> Any:
        started.set()
        release.wait(30)
        return real(*args, **kwargs) if call_through else None

    monkeypatch.setattr(git_porcelain, name, held)
    return started, release


async def _while_held(sync: HistorySync, started: threading.Event, release: threading.Event, write: Any) -> Any:
    """Start ``sync``, run ``write`` once the held call has started, then let it finish."""
    task = asyncio.create_task(sync.sync())
    await asyncio.to_thread(started.wait, 30)
    try:
        # Under 30 s, where the held call gives up: a write that waited for it fails here.
        # Not tighter: a create alone takes ~1 s and much more under `make check` load.
        await asyncio.wait_for(write(), timeout=20)
    finally:
        release.set()
    return await task


def test_a_write_during_a_slow_fetch_does_not_wait_for_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c, _, other = _vault_with_remote(tmp_path, "sync-slow-fetch")
    _publish(other, "Notes/fabrikam.md", _note("Fabrikam"))
    started, release = _held(monkeypatch, "fetch")

    result = run(_while_held(_sync(c), started, release, lambda: c.entity_router.create(type_="note", id_="robin", title="Robin Vale")))

    vault = c.layout.vault_root
    assert result.merge == "merged"  # the sync merged on top of the update's commit
    assert c.graph.get_node("kay://entity/note/robin") is not None
    assert c.graph.get_node("kay://entity/note/fabrikam") is not None
    assert _git(vault, "ls-files", "Notes/robin.md").strip() == "Notes/robin.md"


def test_a_slow_lfs_download_does_not_hold_the_write_scope(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c, _, other = _vault_with_remote(tmp_path, "sync-slow-lfs")
    _publish(other, "Notes/fabrikam.md", _note("Fabrikam"))
    monkeypatch.setattr(c.history, "lfs_ready", lambda: True)
    monkeypatch.setattr(git_porcelain, "lfs_checkout", lambda *_a, **_k: None)
    started, release = _held(monkeypatch, "lfs_fetch", call_through=False)

    result = run(_while_held(_sync(c), started, release, lambda: c.entity_router.create(type_="note", id_="zephyr", title="Zephyr launch")))

    assert result.state == "ok"
    assert c.graph.get_node("kay://entity/note/zephyr") is not None


class _ScopeSpy:
    """A write scope that only counts entries."""

    def __init__(self) -> None:
        self.entries = 0

    @contextlib.asynccontextmanager
    async def __call__(self, **_kw: Any) -> Any:
        self.entries += 1
        yield


def test_a_failed_fetch_never_takes_the_write_scope(tmp_path: Path) -> None:
    vault, _ = _setup(tmp_path)
    head = _git(vault, "rev-parse", "HEAD").strip()
    _git(vault, "remote", "set-url", "origin", str(tmp_path / "no-such.git"))
    spy = _ScopeSpy()
    engine = HistorySync(vault, instance="box", status_path=tmp_path / "history-status.json", clock=_Clock(), scope=spy)  # type: ignore[arg-type]

    result = run(engine.sync())

    assert result.state in ("offline", "auth", "error")
    assert read_status(tmp_path / "history-status.json").state == result.state
    assert spy.entries == 0
    assert _git(vault, "rev-parse", "HEAD").strip() == head


def test_a_sync_reindex_parses_only_what_the_merge_changed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c, _, other = _vault_with_remote(tmp_path, "sync-merged-only")
    vault = c.layout.vault_root
    for i in range(200):
        (vault / "Notes" / f"n{i}.md").parent.mkdir(parents=True, exist_ok=True)
        (vault / "Notes" / f"n{i}.md").write_text(_note(f"Note {i}"), encoding="utf-8")
    _git(vault, "add", "-A")
    _git(vault, "-c", "user.name=S", "-c", "user.email=s@example.com", "commit", "-qm", "two hundred notes")
    _git(vault, "push", "-q")
    run(c.admin_router.reconcile())
    _git(other, "pull", "-q")
    _publish(other, "Notes/n7.md", _note("Note 7", "Changed on the laptop.\n"))
    parsed: list[str] = []
    real = reconciler.read_document
    monkeypatch.setattr(reconciler, "read_document", lambda v, rel: (parsed.append(rel), real(v, rel))[1])

    result = run(_sync(c).sync())

    assert result.merge == "fast_forward"
    assert parsed == ["Notes/n7.md"]
    node = c.graph.get_node("kay://entity/note/n7")
    assert node is not None
    assert "Changed on the laptop." in (vault / "Notes" / "n7.md").read_text(encoding="utf-8")
