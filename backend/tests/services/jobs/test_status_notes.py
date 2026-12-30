from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest
from git_porcelain import RefTaken
from git_porcelain.testing import git

from a2kay.services.jobs.status_notes import StatusIssue, StatusNote, StatusNotes

if TYPE_CHECKING:
    from pathlib import Path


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


def test_publication_replaces_legacy_note_even_when_issue_identities_match(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    issue = StatusIssue(subject="sync", code="sync_stopped", since=datetime(2026, 12, 30, tzinfo=UTC), reason="secret-dock", fix="resolve")
    legacy = StatusNote.model_validate({"server": "harbor", "issues": [issue.model_dump(mode="json")]})
    local = StatusNote(server="harbor", issues=[issue], format_version=1)
    published = []

    def empty_commit(_vault: Path, message: str, **_kwargs: object) -> str:
        published.append(message)
        return "new-token"

    def push_refs(*_args: object, **_kwargs: object) -> list[object]:
        return [RefTaken("new-token")]

    monkeypatch.setattr("git_porcelain.empty_commit", empty_commit)
    monkeypatch.setattr("git_porcelain.push_refs", push_refs)
    StatusNotes(tmp_path, "harbor")._publish("origin", {}, local, "old-token", legacy)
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
    note = StatusNote(server="harbor", issues=[issue], unpushed=2)
    writer, reader = StatusNotes(one, "harbor"), StatusNotes(two, "island")
    assert writer.exchange(note) == []
    ref = "refs/a2kay/status/harbor"
    token = git(one, "ls-remote", "origin", ref)
    assert reader.exchange(StatusNote(server="island")) == [note]
    assert reader.exchange(StatusNote(server="island"))[0].warnings()[0].message.startswith("on harbor: sync")
    offline = tmp_path / "offline.git"
    remote.rename(offline)
    assert reader.exchange(StatusNote(server="island")) == [note]
    offline.rename(remote)
    assert StatusNotes(one, "harbor").exchange(note.model_copy(update={"unpushed": 9})) == []
    assert git(one, "ls-remote", "origin", ref) == token
    writer.exchange(note.model_copy(update={"issues": [issue.model_copy(update={"reason": "Changed wording"})]}))
    assert git(one, "ls-remote", "origin", ref) == token
    shifted = issue.model_copy(update={"since": issue.since + timedelta(days=1)})
    StatusNotes(one, "harbor").exchange(note.model_copy(update={"issues": [shifted]}))
    assert git(one, "ls-remote", "origin", ref) == token
    assert reader.exchange(StatusNote(server="island")) == [note]
    assert git(one, "show", "-s", "--format=%P", token.split()[0]).strip() == ""
    assert git(one, "ls-tree", token.split()[0]) == ""
    writer.exchange(StatusNote(server="harbor"))
    assert reader.exchange(StatusNote(server="island")) == []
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
