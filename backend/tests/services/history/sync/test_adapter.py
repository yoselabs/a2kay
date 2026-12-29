from __future__ import annotations

import asyncio
import os
from types import SimpleNamespace
from typing import TYPE_CHECKING, override

import git_porcelain as git
import pytest
from git_porcelain.history import log_range
from git_porcelain.testing import git as command

from a2kay.core.files import frontmatter_io
from a2kay.core.record_merge import Field, Writer
from a2kay.services.history.commits import DirtyResult, NullHistory
from a2kay.services.history.side_history import read_sides
from a2kay.services.history.sync import adapter, snapshots
from a2kay.services.history.sync.notices import Pending, file_pending

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from pathlib import Path


_SCHEMA = """name: note
when_to_use: Demo notes
id: {type: number}
file_pattern: Notes/{id}.md
shape: leaf
fields:
  - {name: title, type: string, required: true}
  - {name: status, type: string}
  - {name: result, type: string}
  - {name: tags, type: 'set[string]'}
conditions:
  - when: {status: done}
    require: [result]
"""
_BASE = b"---\ntitle: Harbor\nstatus: pending\nresult: initial\ntags: []\n---\nPlan\n"


def _write(
    repo: Path, changes: dict[str, bytes | None], *, principal: str = "cli", run: str | None = None, paid: str | None = None
) -> None:
    for path, data in changes.items():
        target = repo / path
        if data is None:
            target.unlink()
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
    message = f"write\n\nA2kay-Principal: {principal}\n"
    if run is not None:
        message += f"A2kay-Job-Run: {run}\n"
    if paid is not None:
        message += f"A2kay-Job-Paid: {paid}\n"
    command(repo, "add", "-A")
    command(repo, "-c", "user.name=Demo", "-c", "user.email=demo@example.invalid", "commit", "-qm", message)


@pytest.fixture
def clones(tmp_path: Path) -> tuple[Path, Path]:
    remote = tmp_path / "remote.git"
    command(tmp_path, "init", "--bare", "-q", "-b", "main", str(remote))
    late = tmp_path / "late"
    command(tmp_path, "clone", "-q", str(remote), str(late))
    _write(late, {".a2kay/ontology/note.yml": _SCHEMA.encode(), "Notes/1.md": _BASE, "diagram.bin": b"\0base"})
    command(late, "push", "-qu", "origin", "main")
    published = tmp_path / "published"
    command(tmp_path, "clone", "-q", str(remote), str(published))
    return late, published


def _merge(late: Path, published: Path) -> git.MergeResult:
    command(published, "push", "-q")
    command(late, "fetch", "-q")
    return adapter.merge(late, "origin/main")


def _pending(late: Path) -> list[Pending]:
    return [Pending.model_validate_json(path.read_text(encoding="utf-8")) for path in (late / ".git/record-merge-asks").glob("*.json")]


@pytest.mark.parametrize("binary", [False, True])
def test_every_two_sided_change_is_resolved_outside_the_worktree(clones: tuple[Path, Path], binary: bool) -> None:
    late, published = clones
    if binary:
        _write(late, {"diagram.bin": b"\0late"})
        _write(published, {"diagram.bin": b"\0published"})
    else:
        _write(late, {"Notes/1.md": _BASE.replace(b"Plan", b"Late plan")})
        _write(published, {"Notes/1.md": _BASE.replace(b"Harbor", b"Pier")})

    result = _merge(late, published)

    assert result.state == "merged"
    assert not (late / ".git/MERGE_HEAD").exists()
    if binary:
        assert (late / "diagram.bin").read_bytes() == b"\0published"
        assert _pending(late)[0].notices[0].content == b"\0late"
    else:
        assert b"Pier" in (late / "Notes/1.md").read_bytes()
        assert b"Late plan" in (late / "Notes/1.md").read_bytes()


@pytest.mark.parametrize("paid", ["yes", "no"])
@pytest.mark.parametrize("published_principal", ["cli", "job:demo", "job:other"])
def test_dropping_a_late_job_also_drops_its_new_records(clones: tuple[Path, Path], paid: str, published_principal: str) -> None:
    late, published = clones
    _write(
        late,
        {"Notes/1.md": _BASE.replace(b"Plan", b"Job plan"), "Notes/2.md": _BASE},
        principal="job:demo",
        run="demo-1",
        paid=paid,
    )
    _write(published, {"Notes/1.md": _BASE.replace(b"Plan", b"Published plan")}, principal=published_principal)

    result = _merge(late, published)

    assert result.state == "merged"
    assert b"Published plan" in (late / "Notes/1.md").read_bytes()
    assert not (late / "Notes/2.md").exists()
    assert not _pending(late)


@pytest.mark.parametrize("after_merge", [False, True])
def test_unpushed_sync_merge_attributes_each_commit_against_its_first_parent(
    clones: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, after_merge: bool
) -> None:
    late, published = clones
    base = command(late, "rev-parse", "HEAD").strip()
    monkeypatch.setenv("GIT_AUTHOR_DATE", "2026-12-29T10:00:00Z")
    _write(late, {"Notes/1.md": _BASE.replace(b"Harbor", b"Local")}, principal="job:local", run="local-1")
    local = command(late, "rev-parse", "HEAD").strip()
    monkeypatch.setenv("GIT_AUTHOR_DATE", "2026-12-29T12:00:00Z")
    _write(published, {"Notes/1.md": _BASE.replace(b"Plan", b"Remote plan")})
    remote = command(published, "rev-parse", "HEAD").strip()
    assert _merge(late, published).state == "merged"
    merged = command(late, "rev-parse", "HEAD").strip()
    assert len(command(late, "show", "-s", "--format=%P", merged).split()) == 2
    final = (late / "Notes/1.md").read_bytes()
    if after_merge:
        monkeypatch.setenv("GIT_AUTHOR_DATE", "2026-12-29T14:00:00Z")
        final = final.replace(b"tags: []", b"tags: [done]")
        _write(late, {"Notes/1.md": final}, principal="job:after", run="after-1")
    commits = log_range(late, base, "HEAD", ambient=os.environ)
    assert merged in {commit.sha for commit in commits}
    assert command(published, "rev-parse", "HEAD").strip() == remote

    side = read_sides(late, base, commits, record_paths={"Notes/1.md"}, ambient=os.environ)["Notes/1.md"]

    times = {commit.sha: commit.at for commit in commits}
    assert side.record == snapshots.record(final)
    expected = {"title": times[local], Field.BODY: times[remote]}
    if after_merge:
        expected["tags"] = commits[-1].at
    assert side.field_times == expected
    assert side.writers == frozenset({Writer.PERSON, Writer.PAID_JOB})
    assert side.job_names == (frozenset({"local", "after"}) if after_merge else frozenset({"local"}))


def test_new_kind_rule_violation_keeps_a_whole_side_and_the_other_in_an_ask(clones: tuple[Path, Path]) -> None:
    late, published = clones
    _write(late, {"Notes/1.md": _BASE.replace(b"result: initial\n", b"")})
    _write(published, {"Notes/1.md": _BASE.replace(b"status: pending", b"status: done")})

    result = _merge(late, published)

    assert result.state == "merged"
    merged = (late / "Notes/1.md").read_bytes()
    assert b"status: pending" in merged or b"result: initial" in merged
    assert _pending(late)[0].notices


def test_schema_set_members_are_merged_even_when_git_reports_a_conflict(clones: tuple[Path, Path]) -> None:
    late, published = clones
    _write(late, {"Notes/1.md": _BASE.replace(b"tags: []", b"tags: [local]")})
    _write(published, {"Notes/1.md": _BASE.replace(b"tags: []", b"tags: [published]")})

    result = _merge(late, published)

    assert result.state == "merged"
    content = snapshots.record((late / "Notes/1.md").read_bytes())
    assert content is not None
    assert content.fields["tags"] == ["published", "local"]
    assert not _pending(late)


def test_failure_to_preserve_dropped_values_prevents_advancement(clones: tuple[Path, Path]) -> None:
    late, published = clones
    _write(late, {"diagram.bin": b"\0late"})
    _write(published, {"diagram.bin": b"\0published"})
    before = command(late, "rev-parse", "HEAD").strip()

    (late / ".git/record-merge-asks").write_text("journal unavailable", encoding="utf-8")
    with pytest.raises(FileExistsError):
        _merge(late, published)

    assert command(late, "rev-parse", "HEAD").strip() == before
    assert (late / "diagram.bin").read_bytes() == b"\0late"


def test_delete_against_edit_refuses_to_leave_a_link_to_the_deleted_record(clones: tuple[Path, Path]) -> None:
    late, published = clones
    _write(late, {"Notes/1.md": _BASE.replace(b"Plan", b"Late plan"), "Notes/2.md": _BASE + b"[[note/1]]\n"})
    _write(published, {"Notes/1.md": None})
    before = command(late, "rev-parse", "HEAD").strip()

    result = _merge(late, published)

    assert result.state == "conflict"
    assert command(late, "rev-parse", "HEAD").strip() == before
    assert (late / "Notes/1.md").exists()
    assert not (late / ".git/MERGE_HEAD").exists()


def test_settings_changed_on_both_sides_need_the_owner_even_if_git_merges_cleanly(clones: tuple[Path, Path]) -> None:
    late, published = clones
    _write(late, {".a2kay/ontology/note.yml": _SCHEMA.replace("name: note", "name: note\ngroup: demo").encode()})
    _write(published, {".a2kay/ontology/note.yml": (_SCHEMA + "guidance: Demo notes\n").encode()})
    before = snapshots.snapshot(late, "HEAD", os.environ)

    result = _merge(late, published)

    assert result.state == "conflict"
    assert snapshots.snapshot(late, "HEAD", os.environ) == before
    assert (late / ".git/record-merge-owner").exists()
    assert not (late / ".git/MERGE_HEAD").exists()


def test_a_failed_advance_preserves_values_without_changing_the_checkout(clones: tuple[Path, Path]) -> None:
    late, published = clones
    _write(late, {"diagram.bin": b"\0late"})
    _write(published, {"diagram.bin": b"\0published", "incoming.txt": b"published file"})
    before = command(late, "rev-parse", "HEAD").strip()
    (late / ".git/info").mkdir(exist_ok=True)
    (late / ".git/info/exclude").write_text("incoming.txt\n", encoding="utf-8")
    (late / "incoming.txt").write_bytes(b"local file")
    with pytest.raises(git.GitError, match="would be overwritten"):
        _merge(late, published)

    assert command(late, "rev-parse", "HEAD").strip() == before
    assert (late / "diagram.bin").read_bytes() == b"\0late"
    assert (late / "incoming.txt").read_bytes() == b"local file"
    assert _pending(late)[0].notices[0].content == b"\0late"
    assert not (late / ".git/MERGE_HEAD").exists()


def test_executable_mode_changes_require_the_owner_before_any_content_is_replaced(clones: tuple[Path, Path]) -> None:
    late, published = clones
    _write(late, {"Notes/1.md": _BASE.replace(b"Plan", b"Late plan")})
    command(late, "update-index", "--chmod=+x", "Notes/1.md")
    command(late, "-c", "user.name=Demo", "-c", "user.email=demo@example.invalid", "commit", "-qm", "make executable")
    (late / "Notes/1.md").chmod(0o755)
    _write(published, {"Notes/1.md": _BASE.replace(b"Harbor", b"Pier")})
    before = command(late, "rev-parse", "HEAD").strip()

    result = _merge(late, published)

    assert result.state == "conflict"
    assert result.error is not None
    assert "modes" in result.error
    assert command(late, "rev-parse", "HEAD").strip() == before
    assert (late / "Notes/1.md").read_bytes() == _BASE.replace(b"Plan", b"Late plan")
    assert (late / "Notes/1.md").stat().st_mode & 0o111


def test_failed_ask_commits_keep_the_journal_and_retry_without_duplicate_asks(clones: tuple[Path, Path]) -> None:
    late, published = clones
    _write(late, {"diagram.bin": b"\0late"})
    _write(published, {"diagram.bin": b"\0published"})
    assert _merge(late, published).state == "merged"
    creates: list[str] = []

    class Asks:
        async def create(self, *, type_: str, title: str, fields: dict[str, object], body: str) -> object:
            creates.append(title)
            path = late / "Asks/001-demo.md"
            path.parent.mkdir(exist_ok=True)
            path.write_text(frontmatter_io.dump(frontmatter_io.Document({"type": type_, "title": title, **fields}, body)), encoding="utf-8")
            return SimpleNamespace(ref="ask/1")

    class History(NullHistory):
        refused = True

        @override
        def record_dirty(
            self, label: str, *, principal: str, select: Callable[[git.StatusEntry], bool], trailers: Iterable[tuple[str, str]] = ()
        ) -> DirtyResult:
            if not self.refused:
                _write(late, {}, principal="sync")
            return DirtyResult(commit=None if self.refused else git.head(late, ambient=os.environ))

    history = History()
    with pytest.raises(ValueError, match="not committed"):
        asyncio.run(file_pending(late, Asks(), history))
    assert _pending(late)[0].notices[0].content == b"\0late"
    history.refused = False
    asyncio.run(file_pending(late, Asks(), history))

    assert len(creates) == 1
    assert not _pending(late)
