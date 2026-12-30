from __future__ import annotations

import asyncio
import contextlib
import shutil
import threading
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import TYPE_CHECKING
from unittest.mock import Mock

import git_porcelain
import pytest
from git_porcelain.testing import git as _git

from a2kay.core.typed_errors import VaultLockedError
from a2kay.core.vault.vault_format import VAULT_FORMAT
from a2kay.services import reconciler
from a2kay.services.history.commits import GitHistory, NullHistory, recover_at_boot
from a2kay.services.history.sync import (
    HistorySync,
    MergeLock,
    alert_text,
    history_sync_for,
    make_history_sync_service,
    read_status,
)
from a2kay.services.history.sync.report import history_report
from a2kay.services.history.sync.status import record_format_refusal
from tests._helpers import latest, run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Coroutine
    from pathlib import Path

    from git_porcelain.real import Done

    from a2kay.app import Components
    from a2kay.wire.models import HistorySyncResult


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


class _Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 9, 29, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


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


@pytest.mark.parametrize("operation", ["fetch", "push"])
@pytest.mark.parametrize("category", ["offline", "auth", "rejected", "other"])
def test_failures_are_bounded_persistent_and_safe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, operation: str, category: git_porcelain.RemoteFailure
) -> None:
    vault, _ = _setup(tmp_path)
    _commit(vault, "a.md")
    clock = _Clock()
    engine = _engine(vault, tmp_path, clock)
    secret = "Restricted/Contoso-secret-id-492.md"
    transfer = getattr(git_porcelain, operation)
    phrase = {
        "offline": "Could not resolve host",
        "auth": "Authentication failed",
        "rejected": "non-fast-forward",
        "other": "unexpected error",
    }[category]
    monkeypatch.setattr(git_porcelain, operation, Mock(side_effect=git_porcelain.RemoteError(f"{phrase}: {secret}", reason=category)))
    for _ in range(12):
        if operation == "fetch":
            run(engine.sync())
        else:
            engine.push_now()
        clock.now += timedelta(seconds=1)
    stored = read_status(engine.status_path)
    assert stored.failure_count == 12
    assert len(stored.failures) == 10
    assert stored.failures[-1].time == (clock.now - timedelta(seconds=1)).isoformat()
    assert stored.failures[-1].reason == ("failed" if category == "other" else f"{category}: {phrase.lower()}")
    assert all(secret not in failure.reason for failure in stored.failures)
    assert all(secret not in failure.reason for failure in history_report(vault, engine.status_path).failures)
    assert "history sync failure:" in caplog.text
    assert secret not in caplog.text
    record_format_refusal(engine.status_path, "format refused")
    restarted = _engine(vault, tmp_path, clock)
    restarted.mark_pending()
    assert read_status(engine.status_path).failure_count == 12
    assert len(history_report(vault, engine.status_path).failures) == 10
    monkeypatch.setattr(git_porcelain, operation, transfer)
    assert run(restarted.sync()).state == "ok"
    assert read_status(engine.status_path).failures == stored.failures
    assert read_status(engine.status_path).failure_count == 12


@pytest.mark.parametrize("finish", [False, True])
def test_server_record_setting_refuses_unswitched_sync_before_clearing_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, finish: bool
) -> None:
    monkeypatch.delenv("A2KAY_SYNC_MERGE", raising=False)
    vault, remote = _setup(tmp_path)
    _commit(vault, "a.md")
    (vault / ".git/a2kay-sync-merge").write_text("records\n")
    lock = vault / ".git/record-merge-owner"
    lock.write_text("owner decision required")
    before = _remote_head(remote)
    transfer = Mock(side_effect=AssertionError("transfer must not run"))
    monkeypatch.setattr(git_porcelain, "fetch", transfer)
    monkeypatch.setattr(git_porcelain, "push", transfer)
    result = run(_engine(vault, tmp_path, _Clock()).sync(finish=finish))
    assert result.state == "blocked"
    assert "start the server" in (result.last_error or "")
    assert "A2KAY_SYNC_MERGE=records" in (result.hint or "")
    assert lock.exists()
    assert _remote_head(remote) == before
    transfer.assert_not_called()


def test_transfers_get_an_hour_and_stop_only_when_stalled(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    vault, _ = _setup(tmp_path)
    _commit(vault, "latest.md")
    fetched = Mock(wraps=git_porcelain.fetch)
    pushed = Mock(wraps=git_porcelain.push)
    monkeypatch.setattr(git_porcelain, "fetch", fetched)
    monkeypatch.setattr(git_porcelain, "push", pushed)
    engine = HistorySync(vault, instance="box", status_path=tmp_path / "status.json", history=GitHistory(vault))

    assert run(engine.sync()).state == "ok"

    for call in (fetched, pushed):
        assert call.call_args.kwargs["timeout"] == 3600
        assert call.call_args.kwargs["config"]["http.lowSpeedTime"] == "600"


def test_a_sync_whose_upload_timed_out_still_packs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    vault, _ = _setup(tmp_path)
    _commit(vault, "latest.md")
    objects = tmp_path / "loose-inputs"
    objects.mkdir()
    inputs: list[str] = []
    for i in range(1100):
        path = objects / str(i)
        path.write_text(f"survey {i}\n", encoding="utf-8")
        inputs.append(str(path))
    _git(vault, "hash-object", "-w", *inputs)
    timed_out = git_porcelain.RemoteError("git push timed out after 3600s", reason="offline")
    monkeypatch.setattr(git_porcelain, "push", Mock(side_effect=timed_out))
    engine = HistorySync(vault, instance="box", status_path=tmp_path / "status.json", history=GitHistory(vault))

    assert run(engine.sync()).state == "offline"

    stats = dict(line.split(": ", 1) for line in _git(vault, "count-objects", "-v").splitlines())
    assert int(stats["count"]) <= 1000


@pytest.mark.parametrize("action", ["sync", "push"])
@pytest.mark.parametrize("failure", [git_porcelain.GitError("pack failed"), git_porcelain.GitTimeout("pack timed out")])
def test_packing_failure_does_not_change_the_sync_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, action: str, failure: git_porcelain.GitError
) -> None:
    vault, remote = _setup(tmp_path)
    _commit(vault, "latest.md")
    objects = tmp_path / "loose-inputs"
    objects.mkdir()
    inputs: list[str] = []
    for i in range(1100):
        path = objects / str(i)
        path.write_text(f"survey {i}\n", encoding="utf-8")
        inputs.append(str(path))
    _git(vault, "hash-object", "-w", *inputs)
    engine = HistorySync(vault, instance="box", status_path=tmp_path / "status.json", history=GitHistory(vault))
    real_run = git_porcelain.RealRepo.run

    def invoke(self: git_porcelain.RealRepo, cwd: Path, *args: str, stdin: str | None = None, timeout: float | None = None) -> Done:
        if "pack-objects" in args:
            raise failure
        return real_run(self, cwd, *args, stdin=stdin, timeout=timeout)

    monkeypatch.setattr(git_porcelain.RealRepo, "run", invoke)
    result = run(engine.sync()) if action == "sync" else engine.push_now()

    assert result.state == "ok"
    assert read_status(engine.status_path).state == "ok"
    assert _remote_head(remote) == _git(vault, "rev-parse", "HEAD").strip()
    assert len([r for r in caplog.records if "pack" in r.message]) == 1


@pytest.mark.parametrize("action", ["sync", "push"])
@pytest.mark.parametrize("disabled", ["read_only", "history_off", "remote_off", "untracked"])
def test_disabled_or_untracked_history_never_packs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, action: str, disabled: str) -> None:
    vault, _ = _setup(tmp_path)
    if disabled == "read_only":
        monkeypatch.setenv("A2KAY_READ_ONLY", "1")
    if disabled == "untracked":
        shutil.rmtree(vault / ".git")
    engine = HistorySync(
        vault,
        instance="box",
        status_path=tmp_path / "status.json",
        mode="off" if disabled == "remote_off" else "auto",
        history=NullHistory() if disabled == "history_off" else GitHistory(vault),
    )
    real_run = git_porcelain.RealRepo.run
    packing = Mock()

    def invoke(self: git_porcelain.RealRepo, cwd: Path, *args: str, timeout: float | None = None) -> Done:
        packing()
        return real_run(self, cwd, *args, timeout=timeout)

    monkeypatch.setattr(git_porcelain.RealRepo, "run", invoke)
    if action == "sync":
        run(engine.sync())
    else:
        engine.push_now()
    packing.assert_not_called()


@pytest.mark.parametrize("setting", ["off", "records"])
@pytest.mark.parametrize("merging", [False, True])
def test_record_owner_marker_only_locks_in_records_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, setting: str, merging: bool
) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MERGE", setting)
    vault, _ = _setup(tmp_path)
    (vault / ".git/record-merge-owner").write_text("owner decision required", encoding="utf-8")
    if merging:
        (vault / ".git/MERGE_HEAD").write_text("unresolved", encoding="utf-8")
    lock = MergeLock(vault)

    assert lock.record_lock() is (setting == "records")
    assert lock.locked() is (merging or setting == "records")
    assert (lock.message() is not None) is lock.locked()
    if not lock.locked():
        lock.refuse("entity.read")


@pytest.mark.parametrize("state", ["ok", "off", "no_remote", "offline"])
@pytest.mark.parametrize("finish", [False, True])
def test_switch_off_sync_discards_owner_marker_before_any_early_return(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, state: str, finish: bool
) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MERGE", "records")
    vault, _ = _setup(tmp_path)
    marker = vault / ".git/record-merge-owner"
    marker.write_text("owner decision required", encoding="utf-8")
    engine = _engine(vault, tmp_path, _Clock(), mode="off" if state == "off" else "auto")
    assert engine.lock.locked()
    if state == "no_remote":
        _git(vault, "remote", "remove", "origin")
    elif state == "offline":
        _git(vault, "remote", "set-url", "origin", str(tmp_path / "missing.git"))

    monkeypatch.setenv("A2KAY_SYNC_MERGE", "off")
    assert run(engine.sync(finish=finish)).state == state
    assert not marker.exists()
    monkeypatch.setenv("A2KAY_SYNC_MERGE", "records")
    assert not engine.lock.locked()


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


def test_a_vault_already_in_a_newer_format_is_neither_synced_nor_pushed(tmp_path: Path) -> None:
    vault, remote = _setup(tmp_path)
    _commit(vault, ".a2kay/vault-format.yml", f"format: {VAULT_FORMAT + 1}\n")
    engine = _engine(vault, tmp_path, _Clock())
    before = _remote_head(remote)

    pushed = engine.push_now()
    synced = run(engine.sync())

    assert pushed.state == synced.state == "format"
    assert any(alert_text(a).startswith("this vault is in format") and "update a2kay and restart" in alert_text(a) for a in pushed.alerts)
    assert _remote_head(remote) == before


def test_refused_credentials_alert_at_once_and_stop_retrying(tmp_path: Path) -> None:
    vault, _ = _setup(tmp_path)
    _commit(vault, "a.md")
    clock = _Clock()
    engine = _engine(vault, tmp_path, clock)
    engine.classify = lambda _stderr: "auth"
    _git(vault, "remote", "set-url", "origin", str(tmp_path / "no-such.git"))

    status = engine.push_now()

    assert status.state == "auth"
    assert "auth" in status.alerts
    assert engine.wants_push() is False
    since = read_status(engine.status_path).stopped_since
    assert since == clock.now.isoformat()
    clock.now += timedelta(hours=3)
    restarted = _engine(vault, tmp_path, clock)
    restarted.classify = lambda _stderr: "auth"
    restarted.push_now()
    assert read_status(engine.status_path).stopped_since == since
    _git(vault, "remote", "set-url", "origin", str(tmp_path / "remote.git"))
    run(restarted.sync())
    assert read_status(engine.status_path).stopped_since is None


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


def test_a_record_merge_marker_does_not_enable_record_merging_when_switched_off(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("A2KAY_SYNC_MERGE", raising=False)
    vault, remote = _setup(tmp_path)
    other = tmp_path / "other"
    _git(tmp_path, "clone", "-q", str(remote), str(other))
    _publish(other, "b.md")
    _commit(vault, "a.md")
    (vault / ".git/record-merge-owner").write_text("owner decision required")

    result = run(_engine(vault, tmp_path, _Clock()).sync())

    assert result.merge == "merged"
    assert _git(vault, "show", "-s", "--format=%B") == "sync: merge origin/main\n\nA2kay-Principal: sync\n\n"
    assert not (vault / ".git/record-merge-asks").exists()


def test_a_server_push_runs_no_pre_push_hook(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    vault, remote = _setup(tmp_path)
    mine = _commit(vault, "a.md")
    marker = tmp_path / "fired"
    hook = vault / ".git" / "hooks" / "pre-push"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(f"#!/bin/sh\ntouch {marker}\n", encoding="utf-8")
    hook.chmod(0o755)
    monkeypatch.delenv("GIT_CONFIG_COUNT")

    status = _engine(vault, tmp_path, _Clock()).push_now()

    assert status.state == "ok"
    assert _remote_head(remote) == mine
    assert not marker.exists()


def test_a_sync_fetch_starts_no_background_maintenance(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    vault, remote = _setup(tmp_path)
    other = tmp_path / "other"
    _git(tmp_path, "clone", "-q", str(remote), str(other))
    theirs = _publish(other, "b.md")
    trace = tmp_path / "git.trace"
    monkeypatch.delenv("GIT_CONFIG_COUNT")
    monkeypatch.setenv("GIT_TRACE", str(trace))

    result = run(_engine(vault, tmp_path, _Clock()).sync())

    assert result.state == "ok"
    assert _git(vault, "rev-parse", "HEAD").strip() == theirs
    assert "maintenance run" not in trace.read_text(encoding="utf-8")


def _run_service(service: Callable[[object], Coroutine[object, object, None]], done: Callable[[], bool], *, settle: float = 0.0) -> None:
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


def _conflicted(tmp_path: Path, name: str) -> tuple[Components, Path, Path]:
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

    run(recover_at_boot(c.write_scope, c.history))
    status = _sync(c).push_now()

    assert _git(vault, "rev-parse", "HEAD").strip() == before
    assert status.state == "conflict"
    assert _remote_head(remote) == remote_before
    assert MergeLock(vault).locked() is True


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


def _held(monkeypatch: pytest.MonkeyPatch, name: str, *, call_through: bool = True) -> tuple[threading.Event, threading.Event]:
    started, release = threading.Event(), threading.Event()
    real = getattr(git_porcelain, name)

    def held(*args: object, **kwargs: object) -> object:
        started.set()
        release.wait(30)
        return real(*args, **kwargs) if call_through else None

    monkeypatch.setattr(git_porcelain, name, held)
    return started, release


async def _while_held(
    sync: HistorySync, started: threading.Event, release: threading.Event, write: Callable[[], Awaitable[object]]
) -> HistorySyncResult:
    task = asyncio.create_task(sync.sync())
    await asyncio.to_thread(started.wait, 30)
    try:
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
    assert result.merge == "merged"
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


def test_a_failed_sync_leaves_a_log_line_naming_the_reason_and_the_retry(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    vault, _remote = _setup(tmp_path)
    _commit(vault, "a.md")
    _git(vault, "remote", "set-url", "origin", "https://127.0.0.1:9/nowhere.git")
    engine = _engine(vault, tmp_path, _Clock())

    with caplog.at_level("WARNING", logger="a2kay.services.history.sync"):
        engine.push_now()

    text = " ".join(r.getMessage() for r in caplog.records)
    assert "history sync: offline" in text
    assert "next attempt in 0:01:00" in text


def test_a_start_up_fetch_that_times_out_does_not_hold_a_later_commit_back_for_a_fetch_interval(tmp_path: Path) -> None:
    vault, remote = _setup(tmp_path)
    other = tmp_path / "other"
    _git(tmp_path, "clone", "-q", str(remote), str(other))
    clock = _Clock()
    engine = _engine(vault, tmp_path, clock)
    real_fetch = engine._fetch
    calls: list[int] = []

    def fetch_once_timing_out(timeout: float) -> bool:
        calls.append(1)
        if len(calls) == 1:
            msg = "git -c timed out after 15.0s"
            raise git_porcelain.RemoteError(msg, reason=git_porcelain.classify_remote_failure(msg))
        return real_fetch(timeout)

    engine._fetch = fetch_once_timing_out  # type: ignore[method-assign]
    service = make_history_sync_service(engine, tick=0.0, commit_time=lambda: clock.now - timedelta(minutes=1))

    async def until(done: Callable[[], bool], seconds: float = 30.0) -> None:
        for _ in range(int(seconds / 0.05)):
            if done():
                return
            await asyncio.sleep(0.05)

    async def scenario() -> None:
        task = asyncio.create_task(service(None))
        await until(lambda: len(calls) >= 1)
        await until(lambda: engine.needs_sync is False and read_status(tmp_path / "history-status.json").state == "offline")
        _publish(other, "theirs.md")
        _commit(vault, "mine.md")
        clock.now += timedelta(minutes=2)
        await until(lambda: _remote_head(remote) == _git(vault, "rev-parse", "HEAD").strip())
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    run(scenario())

    assert _remote_head(remote) == _git(vault, "rev-parse", "HEAD").strip(), "the commit never reached the remote"


@pytest.mark.parametrize(
    ("message", "state"),
    [
        ("git -c exited 2: Could not scan for Git LFS files", "failed"),
        ("git -c exited 2: dial tcp: lookup github.com: no such host", "offline"),
        ("git push exited 128: fatal: the remote end hung up unexpectedly", "offline"),
    ],
)
def test_a_failure_on_this_machine_is_not_reported_as_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, message: str, state: str
) -> None:
    vault, _remote = _setup(tmp_path)
    _commit(vault, "latest.md")
    failure = git_porcelain.RemoteError(message, reason=git_porcelain.classify_remote_failure(message))
    monkeypatch.setattr(git_porcelain, "push", Mock(side_effect=failure))
    clock = _Clock()
    engine = _engine(vault, tmp_path, clock)

    first = engine.push_now()
    clock.now += timedelta(hours=25)
    later = engine.push_now()

    assert (first.state, later.state) == (state, state)
    assert f"{state}>24h" in later.alerts
    assert ("failed" in first.alerts) is (state == "failed")
