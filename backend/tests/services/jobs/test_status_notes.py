from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest
from git_porcelain import RefLease, RefTaken
from git_porcelain.testing import git

from a2kay.services.jobs.status_notes import StatusIssue, StatusNote, StatusNotes, make_status_note_service, status_server_name

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.wire.models.intro import JobWarning


def _empty_commit(*_args: object, **_kwargs: object) -> str:
    return "local-token"


def _push_refs(*_args: object, **_kwargs: object) -> list[RefTaken]:
    return [RefTaken("refs/a2kay/status/harbor")]


@pytest.mark.parametrize("version", [0, 1, 2])
@pytest.mark.parametrize("count", [None, 3])
def test_peer_notes_never_repeat_unvetted_free_text(version: int, count: int | None) -> None:
    note = StatusNote.model_validate(
        {
            "server": "harbor",
            "format_version": version,
            "issues": [
                {
                    "subject": "sync",
                    "code": "sync_stopped",
                    "since": "2026-12-30T00:00:00Z",
                    "reason": "Projects/secret-dock/README.md",
                    "fix": "open [[project/secret-dock]]",
                    "file_count": count,
                }
            ],
        }
    )
    warning = note.warnings()[0]
    assert "secret-dock" not in warning.model_dump_json()
    assert warning.subject == "sync"
    assert warning.code == "peer:harbor:sync_stopped"
    assert "a2kay" in warning.fix
    if count is not None:
        assert "3 file(s) affected" in warning.reason


@pytest.mark.parametrize("version", [0, 1])
def test_publication_replaces_legacy_note_even_when_issue_identities_match(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: int
) -> None:
    issue = StatusIssue(subject="sync", code="sync_stopped", since=datetime(2026, 12, 30, tzinfo=UTC), reason="secret-dock", fix="resolve")
    legacy = StatusNote(server="harbor", issues=[issue], format_version=version, written_at=issue.since)
    local = StatusNote(server="harbor", issues=[issue], format_version=2)
    published = []

    def empty_commit(_vault: Path, message: str, **_kwargs: object) -> str:
        published.append(message)
        return "new-token"

    def push_refs(*_args: object, **_kwargs: object) -> list[object]:
        return [RefTaken("new-token")]

    monkeypatch.setattr("git_porcelain.empty_commit", empty_commit)
    monkeypatch.setattr("git_porcelain.push_refs", push_refs)
    StatusNotes(tmp_path, "harbor", now=lambda: issue.since)._publish("origin", {}, local, "old-token", legacy)
    assert len(published) == 1
    assert "secret-dock" not in published[0]


def test_two_servers_publish_read_clear_and_preserve_branches_during_conflict(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("A2KAY_HISTORY_REMOTE", raising=False)
    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "--bare", "-b", "main", str(remote))
    one, two = tmp_path / "one", tmp_path / "two"
    git(tmp_path, "clone", str(remote), str(one))
    git(one, "commit", "--allow-empty", "-m", "Fictional seed")
    git(one, "push", "-u", "origin", "main")
    git(tmp_path, "clone", str(remote), str(two))
    head = git(one, "rev-parse", "HEAD")
    git(one, "switch", "-c", "other")
    (one / "note.md").write_text("Other version")
    git(one, "add", "note.md")
    git(one, "commit", "-m", "Fictional other")
    git(one, "switch", "main")
    (one / "note.md").write_text("Main version")
    git(one, "add", "note.md")
    git(one, "commit", "-m", "Fictional main")
    with pytest.raises(AssertionError, match="failed"):
        git(one, "merge", "other")
    branches = git(one, "show-ref", "--heads")
    index = (one / ".git" / "index").read_bytes()
    contents = (one / "note.md").read_bytes()
    issue = StatusIssue(subject="sync", code="sync_stopped", since=datetime(2026, 12, 30, tzinfo=UTC), reason="conflict", fix="resolve")
    clock = [issue.since]
    note = StatusNote(server="harbor", issues=[issue], unpushed=2, format_version=2, written_at=clock[0])
    healthy = StatusNote(server="island", format_version=2, written_at=clock[0])
    writer, reader = StatusNotes(one, "harbor", now=lambda: clock[0]), StatusNotes(two, "island", now=lambda: clock[0])
    assert writer.exchange(note) == []
    ref = "refs/a2kay/status/harbor"
    token = git(one, "ls-remote", "origin", ref)
    assert reader.exchange(healthy) == [note]
    assert reader.exchange(healthy)[0].warnings()[0].message.startswith("on harbor: sync")
    remote.rename(tmp_path / "offline.git")
    assert reader.exchange(healthy) == [note]
    (tmp_path / "offline.git").rename(remote)
    assert StatusNotes(one, "harbor", now=lambda: clock[0]).exchange(note.model_copy(update={"unpushed": 9})) == [healthy]
    assert git(one, "ls-remote", "origin", ref) == token
    writer.exchange(note.model_copy(update={"issues": [issue.model_copy(update={"reason": "Changed wording"})]}))
    assert git(one, "ls-remote", "origin", ref) == token
    StatusNotes(one, "harbor", now=lambda: clock[0]).exchange(
        note.model_copy(update={"issues": [issue.model_copy(update={"since": issue.since + timedelta(days=1)})]})
    )
    assert git(one, "ls-remote", "origin", ref) == token
    assert reader.exchange(healthy) == [note]
    assert git(one, "show", "-s", "--format=%P", token.split()[0]).strip() == ""
    assert git(one, "ls-tree", token.split()[0]) == ""
    clock[0] += timedelta(hours=6)
    writer.exchange(note)
    assert git(one, "ls-remote", "origin", ref) != token
    token = git(one, "ls-remote", "origin", ref)
    assert git(one, "show", "-s", "--format=%P", token.split()[0]).strip() == ""
    assert git(one, "ls-tree", token.split()[0]) == ""
    note = note.model_copy(update={"written_at": clock[0]})
    assert reader.exchange(healthy) == [note]
    note = StatusNote(server="harbor", format_version=2, written_at=clock[0])
    writer.exchange(note)
    assert reader.exchange(healthy) == [note]
    assert git(one, "show-ref", "--heads") == branches
    assert (one / ".git" / "index").read_bytes() == index
    assert (one / "note.md").read_bytes() == contents
    assert git(two, "rev-parse", "HEAD") == head


def test_off_and_no_remote_log_once_without_writing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("A2KAY_HISTORY_REMOTE", "off")
    store = StatusNotes(tmp_path, "harbor")
    assert store.exchange(StatusNote(server="harbor")) == []
    assert store.exchange(StatusNote(server="harbor")) == []
    assert len(caplog.records) == 1
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    ("version", "age", "expected"),
    [(2, 12, False), (2, 36, False), (2, 37, True), (1, 72, False), (0, 72, False), (3, 72, False)],
)
def test_only_heartbeat_notes_warn_after_thirty_six_hours(version: int, age: int, expected: bool) -> None:
    written = datetime(2026, 12, 30, tzinfo=UTC)
    note = StatusNote(server="harbor", format_version=version, written_at=written)
    warnings = note.warnings(now=written + timedelta(hours=age))
    assert bool(warnings) is expected
    if expected:
        warning = warnings[0]
        assert warning.code == "peer:harbor:silent"
        assert warning.since == written
        assert warning.message.startswith(f"harbor has been silent since {written.isoformat()}")
        assert "git push origin --delete refs/a2kay/status/harbor" in warning.fix


def test_missing_heartbeat_timestamp_never_marks_a_peer_silent() -> None:
    note = StatusNote(server="harbor", format_version=2)
    assert note.warnings(now=datetime(2026, 12, 30, tzinfo=UTC)) == []


@pytest.mark.parametrize(("hours", "publish"), [(0, False), (5, False), (6, True), (48, True)])
def test_healthy_heartbeat_republishes_every_six_hours(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, hours: int, publish: bool) -> None:
    written = datetime(2026, 12, 30, tzinfo=UTC)
    now = written + timedelta(hours=hours)
    previous = StatusNote(server="harbor", format_version=2, written_at=written)
    published: list[StatusNote] = []
    leases: list[RefLease] = []

    def empty_commit(_vault: Path, message: str, **_kwargs: object) -> str:
        published.append(StatusNote.model_validate_json(message))
        return "new-token"

    def push_refs(_vault: Path, _remote: str, refs: list[RefLease], **_kwargs: object) -> list[object]:
        leases.extend(refs)
        return [RefTaken("new-token")]

    monkeypatch.setattr("git_porcelain.empty_commit", empty_commit)
    monkeypatch.setattr("git_porcelain.push_refs", push_refs)
    StatusNotes(tmp_path, "harbor", now=lambda: now)._publish("origin", {}, previous, "old-token", previous)
    assert bool(published) is publish
    assert bool(leases) is publish
    if publish:
        assert published[0].written_at == now
        assert published[0].issues == []
        assert leases == [RefLease("refs/a2kay/status/harbor", "new-token", "old-token")]


def test_status_identity_survives_hostname_changes_and_honors_explicit_names(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("A2KAY_SERVER", raising=False)
    assert status_server_name(tmp_path, hostname=lambda: "harbor") == "harbor"
    assert status_server_name(tmp_path, hostname=lambda: "island") == "harbor"
    monkeypatch.setenv("A2KAY_SERVER", "  pier  ")
    assert status_server_name(tmp_path, hostname=lambda: "island") == "pier"
    monkeypatch.setenv("A2KAY_SERVER", "  ")
    assert status_server_name(tmp_path, hostname=lambda: "island") == "harbor"


@pytest.mark.parametrize("failure", ["ls-remote", "fetch", "show"])
def test_silence_is_suppressed_during_local_fetch_failure_and_recovers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    written = datetime(2026, 12, 30, tzinfo=UTC)
    now = written + timedelta(hours=48)
    peer = StatusNote(server="island", format_version=2, written_at=written)
    available = True

    def run(_vault: Path, *args: str, **_kwargs: object) -> str:
        if not available and args[0] == failure:
            message = "offline"
            raise OSError(message)
        if args[0] == "ls-remote":
            return "peer-token\trefs/a2kay/status/island"
        if args[0] == "show":
            return peer.model_dump_json()
        return ""

    monkeypatch.setattr("git_porcelain.run_git", run)
    monkeypatch.setattr("git_porcelain.empty_commit", _empty_commit)
    monkeypatch.setattr("git_porcelain.push_refs", _push_refs)
    store = StatusNotes(tmp_path, "harbor", now=lambda: now, remote=lambda _ambient: "origin")
    local = StatusNote(server="harbor", format_version=2)
    store.exchange(local)
    assert store.warnings()[0].code == "peer:island:silent"
    available = False
    store.exchange(local)
    assert store.warnings() == []
    available = True
    store.exchange(local)
    assert store.warnings()[0].code == "peer:island:silent"
    peer = peer.model_copy(update={"written_at": now})
    store.exchange(local)
    assert store.warnings() == []


def test_retirement_command_uses_the_vault_upstream_remote(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    written = datetime(2026, 12, 30, tzinfo=UTC)
    peer = StatusNote(server="island", format_version=2, written_at=written)

    def run(_vault: Path, *args: str, **_kwargs: object) -> str:
        if args[0] == "ls-remote":
            return "peer-token\trefs/a2kay/status/island"
        return peer.model_dump_json() if args[0] == "show" else ""

    monkeypatch.setattr("git_porcelain.run_git", run)
    monkeypatch.setattr("git_porcelain.empty_commit", _empty_commit)
    monkeypatch.setattr("git_porcelain.push_refs", _push_refs)
    notes = StatusNotes(tmp_path, "harbor", now=lambda: written + timedelta(hours=37), remote=lambda _ambient: "harbor-remote")
    notes.exchange(StatusNote(server="harbor", format_version=2))
    assert "git push harbor-remote --delete refs/a2kay/status/island" in notes.warnings()[0].fix


def test_status_identity_uses_the_winner_of_concurrent_creation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("A2KAY_SERVER", raising=False)

    def write_new(path: Path, _text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("island", encoding="utf-8")
        raise FileExistsError

    monkeypatch.setattr("atomic_io.write_new_text", write_new)
    assert status_server_name(tmp_path, hostname=lambda: "harbor") == "island"


def test_service_publishes_healthy_heartbeat_and_delivers_peer_silence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    now = datetime(2026, 12, 30, tzinfo=UTC)
    peer = StatusNote(server="island", format_version=2, written_at=now - timedelta(hours=37))
    published: list[StatusNote] = []
    received: list[JobWarning] = []
    monkeypatch.setenv("A2KAY_SERVER", "harbor")

    def run(_vault: Path, *args: str, **_kwargs: object) -> str:
        if args[0] == "ls-remote":
            return "peer-token\trefs/a2kay/status/island"
        return peer.model_dump_json() if args[0] == "show" else ""

    def empty_commit(_vault: Path, message: str, **_kwargs: object) -> str:
        published.append(StatusNote.model_validate_json(message))
        return "new-token"

    monkeypatch.setattr("git_porcelain.run_git", run)
    monkeypatch.setattr("git_porcelain.empty_commit", empty_commit)
    monkeypatch.setattr("git_porcelain.push_refs", _push_refs)

    async def go() -> None:
        delivered = asyncio.Event()

        def receive(warnings: list[JobWarning]) -> None:
            received.extend(warnings)
            delivered.set()

        service = make_status_note_service(
            StatusNotes(tmp_path, "harbor", now=lambda: now, remote=lambda _ambient: "origin"),
            local=list,
            receive=receive,
            pending=lambda: 0,
        )
        task = asyncio.ensure_future(service(SimpleNamespace()))
        try:
            async with asyncio.timeout(1):
                await delivered.wait()
        finally:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

    asyncio.run(go())
    assert published == [StatusNote(server="harbor", format_version=2, written_at=now)]
    assert [warning.code for warning in received] == ["peer:island:silent"]
