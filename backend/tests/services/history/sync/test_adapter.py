from __future__ import annotations

import asyncio
import json
import os
import re
import sys
from dataclasses import dataclass, field
from hashlib import sha256
from importlib.resources import files
from pathlib import Path
from threading import get_ident
from types import SimpleNamespace
from typing import TYPE_CHECKING, override

import git_porcelain as git
import pytest
from git_porcelain.history import log_range
from git_porcelain.testing import git as command

from a2kay.core.files import frontmatter_io
from a2kay.core.record_merge import Field, Writer
from a2kay.core.sensitivity import FULL
from a2kay.core.uri import inline_uri
from a2kay.core.vault.attachments import attachments_dir
from a2kay.services.graph.indexer import index_vault
from a2kay.services.graph.store import GraphStore
from a2kay.services.history.commits import DirtyResult, NullHistory
from a2kay.services.history.side_history import read_sides
from a2kay.services.history.sync import HistorySync, adapter, limits, records, snapshots
from a2kay.services.history.sync.notices import Pending, file_pending
from tests.services.history.sync.task_number_fixtures import HOLDER_SCHEMA as _TASK_HOLDER
from tests.services.history.sync.task_number_fixtures import task_document as _task_document
from tests.services.history.sync.task_number_fixtures import task_holders as _task_holders

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping
    from typing import Any

    from git_porcelain.real import Done

    from a2kay.core.schema import EntityType
    from a2kay.services.graph.store import Node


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
BASE = b"---\ntitle: Harbor\nstatus: pending\nresult: initial\ntags: []\n---\nPlan\n"


def write(repo: Path, changes: dict[str, bytes | None], *, principal: str = "cli", run: str | None = None, paid: str | None = None) -> None:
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
    write(late, {".a2kay/ontology/note.yml": _SCHEMA.encode(), "Notes/1.md": BASE, "diagram.bin": b"\0base"})
    command(late, "push", "-qu", "origin", "main")
    published = tmp_path / "published"
    command(tmp_path, "clone", "-q", str(remote), str(published))
    return late, published


def merge(late: Path, published: Path) -> git.MergeResult:
    command(published, "push", "-q")
    command(late, "fetch", "-q")
    return adapter.merge(late, "origin/main")


def pending(late: Path) -> list[Pending]:
    return [Pending.model_validate_json(path.read_text(encoding="utf-8")) for path in (late / ".git/record-merge-asks").glob("*.json")]


@pytest.mark.parametrize("operation", ["merge-tree", "merge-base", "diff-tree", "ls-tree"])
def test_record_merge_git_timeout_is_reported_before_publication(
    clones: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, operation: str
) -> None:
    late, remote = clones
    write(late, {"Notes/1.md": BASE.replace(b"Plan", b"Late plan")})
    write(remote, {"Notes/1.md": BASE.replace(b"Harbor", b"Pier")})
    command(remote, "push", "-q")
    command(late, "fetch", "-q")
    before = command(late, "rev-parse", "HEAD").strip()
    original = (late / "Notes/1.md").read_bytes()
    real = git.RealRepo.try_run

    def invoke(self: git.RealRepo, cwd: Path, *args: str, **kwargs: Any) -> Done:
        if operation in args:
            timeout = kwargs.get("timeout") or self.read_timeout
            assert timeout is not None
            assert 0 < timeout <= 60
            msg = f"git {operation} timed out after 60s"
            raise git.GitTimeout(msg)
        return real(self, cwd, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(git.RealRepo, "try_run", invoke)
        result = adapter.merge(late, "origin/main")

    assert result.state == "blocked"
    assert result.error is not None
    assert f"git {operation} timed out" in result.error
    assert command(late, "rev-parse", "HEAD").strip() == before
    assert (late / "Notes/1.md").read_bytes() == original
    assert not command(late, "status", "--porcelain").strip()
    assert not (late / ".git/MERGE_HEAD").exists()
    assert not (late / ".git/index.lock").exists()


def test_record_merge_python_deadline_is_reported_before_publication(clones: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    late, published = clones
    write(late, {"Notes/1.md": BASE.replace(b"Plan", b"Late plan")})
    write(published, {"Notes/1.md": BASE.replace(b"Harbor", b"Pier")})
    command(published, "push", "-q")
    command(late, "fetch", "-q")
    before = command(late, "rev-parse", "HEAD").strip()
    now = [0.0]
    real = records.plan

    def expired(
        base: Mapping[str, bytes],
        published: Mapping[str, bytes],
        late: Mapping[str, bytes],
        *,
        schemas: Mapping[str, EntityType],
        history: records.MergeHistory,
    ) -> records.MergePlan:
        now[0] = limits.MERGE_SECONDS + 1
        return real(base, published, late, schemas=schemas, history=history)

    monkeypatch.setattr(limits, "monotonic", lambda: now[0])
    monkeypatch.setattr(records, "plan", expired)
    result = adapter.merge(late, "origin/main")

    assert result.state == "blocked"
    assert result.error is not None
    assert "record merge timed out" in result.error
    assert command(late, "rev-parse", "HEAD").strip() == before
    assert not command(late, "status", "--porcelain").strip()
    assert not (late / ".git/MERGE_HEAD").exists()


@pytest.mark.parametrize("directory", ["ontology", "aspects"])
def test_schema_paths_cannot_escape_the_merge_folder(directory: str) -> None:
    path = f".a2kay/{directory}/../../../x.yml"
    with pytest.raises(ValueError, match="unsafe schema path"):
        snapshots.ontology({path: b"name: escaped\n"})


@pytest.mark.parametrize("unchanged", [0, 150])
def test_one_record_sync_has_a_fixed_git_process_budget(clones: tuple[Path, Path], unchanged: int) -> None:
    late, published = clones
    if unchanged:
        write(late, {f"Notes/{i + 2}.md": BASE for i in range(unchanged)})
        command(late, "push", "-q")
        command(published, "pull", "-q")
    write(late, {"Notes/1.md": BASE.replace(b"Plan", b"Late plan")})
    write(published, {"Notes/1.md": BASE.replace(b"Harbor", b"Pier")})
    command(published, "push", "-q")
    command(late, "fetch", "-q")
    calls: list[str] = []
    active = True

    def observed(event: str, arguments: tuple[object, ...]) -> None:
        if active and event == "subprocess.Popen":
            calls.append(str(arguments[1]))

    sys.addaudithook(observed)
    try:
        result = adapter.merge(late, "origin/main")
    finally:
        active = False

    assert result.state == "merged", result.error
    assert len(calls) < 100, len(calls)
    assert sum("--batch" in call for call in calls) == 1
    assert sum("cat-file" in call for call in calls) == 1
    assert sum("hash-object" in call for call in calls) <= 1


@pytest.mark.parametrize("deleting", [False, True])
def test_sparse_merges_keep_unchanged_identity_reservations_and_references(clones: tuple[Path, Path], deleting: bool) -> None:
    late, published = clones
    unchanged = BASE + b"[[note/1]]\n"
    write(late, {"Notes/3.md": unchanged})
    command(late, "push", "-q")
    command(published, "pull", "-q")
    if deleting:
        write(late, {"diagram.bin": b"\0late"})
        write(published, {"Notes/1.md": None})
    else:
        write(late, {"Notes/2.md": BASE + b"[[note/2]]\n"})
        write(published, {"Notes/2.md": BASE + b"Published\n"})

    result = merge(late, published)

    assert result.state == "merged", result.error
    assert (late / "Notes/3.md").read_bytes() == unchanged
    if not deleting:
        assert (late / "Notes/4.md").read_bytes() == BASE + b"[[note/4]]\n"


@pytest.mark.parametrize("binary", [False, True])
def test_every_two_sided_change_is_resolved_outside_the_worktree(clones: tuple[Path, Path], binary: bool) -> None:
    late, published = clones
    if binary:
        write(late, {"diagram.bin": b"\0late"})
        write(published, {"diagram.bin": b"\0published"})
    else:
        write(late, {"Notes/1.md": BASE.replace(b"Plan", b"Late plan")})
        write(published, {"Notes/1.md": BASE.replace(b"Harbor", b"Pier")})

    result = merge(late, published)

    assert result.state == "merged"
    assert not (late / ".git/MERGE_HEAD").exists()
    if binary:
        assert (late / "diagram.bin").read_bytes() == b"\0published"
        assert pending(late)[0].notices[0].content == b"\0late"
    else:
        assert b"Pier" in (late / "Notes/1.md").read_bytes()
        assert b"Late plan" in (late / "Notes/1.md").read_bytes()


def test_an_unresolved_git_conflict_cannot_be_committed(clones: tuple[Path, Path]) -> None:
    late, published = clones
    write(late, {"Notes/1.md": BASE.replace(b"Plan", b"Late plan")})
    write(published, {"Notes/1.md": BASE.replace(b"Plan", b"Published plan")})
    before = command(late, "rev-parse", "HEAD").strip()
    command(published, "push", "-q")
    command(late, "fetch", "-q")
    merged = git.merge_tree(late, "HEAD", "origin/main", ambient=os.environ)
    with pytest.raises(git.UnmergedPaths):
        adapter._commit(late, merged, records.MergePlan({}, sources=({}, {}, {})), ([], []))

    assert command(late, "rev-parse", "HEAD").strip() == before
    assert (late / "Notes/1.md").read_bytes() == BASE.replace(b"Plan", b"Late plan")
    assert not (late / ".git/MERGE_HEAD").exists()


@pytest.mark.parametrize("paid", ["yes", "no"])
@pytest.mark.parametrize("published_principal", ["cli", "job:demo", "job:other"])
def test_dropping_a_late_job_also_drops_its_new_records(clones: tuple[Path, Path], paid: str, published_principal: str) -> None:
    late, published = clones
    write(
        late,
        {"Notes/1.md": BASE.replace(b"Plan", b"Job plan"), "Notes/2.md": BASE},
        principal="job:demo",
        run="demo-1",
        paid=paid,
    )
    write(published, {"Notes/1.md": BASE.replace(b"Plan", b"Published plan")}, principal=published_principal)

    result = merge(late, published)

    assert result.state == "merged"
    assert b"Published plan" in (late / "Notes/1.md").read_bytes()
    assert not (late / "Notes/2.md").exists()
    assert not pending(late)


@pytest.mark.parametrize("after_merge", [False, True])
def test_unpushed_sync_merge_attributes_each_commit_against_its_first_parent(
    clones: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, after_merge: bool
) -> None:
    late, published = clones
    base = command(late, "rev-parse", "HEAD").strip()
    monkeypatch.setenv("GIT_AUTHOR_DATE", "2026-12-29T10:00:00Z")
    write(late, {"Notes/1.md": BASE.replace(b"Harbor", b"Local")}, principal="job:local", run="local-1")
    local = command(late, "rev-parse", "HEAD").strip()
    monkeypatch.setenv("GIT_AUTHOR_DATE", "2026-12-29T12:00:00Z")
    write(published, {"Notes/1.md": BASE.replace(b"Plan", b"Remote plan")})
    remote = command(published, "rev-parse", "HEAD").strip()
    assert merge(late, published).state == "merged"
    merged = command(late, "rev-parse", "HEAD").strip()
    assert len(command(late, "show", "-s", "--format=%P", merged).split()) == 2
    final = (late / "Notes/1.md").read_bytes()
    if after_merge:
        monkeypatch.setenv("GIT_AUTHOR_DATE", "2026-12-29T14:00:00Z")
        final = final.replace(b"tags: []", b"tags: [done]")
        write(late, {"Notes/1.md": final}, principal="job:after", run="after-1")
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
    write(late, {"Notes/1.md": BASE.replace(b"result: initial\n", b"")})
    write(published, {"Notes/1.md": BASE.replace(b"status: pending", b"status: done")})

    result = merge(late, published)

    assert result.state == "merged"
    merged = (late / "Notes/1.md").read_bytes()
    assert b"status: pending" in merged or b"result: initial" in merged
    assert pending(late)[0].notices


def test_schema_set_members_are_merged_even_when_git_reports_a_conflict(clones: tuple[Path, Path]) -> None:
    late, published = clones
    write(late, {"Notes/1.md": BASE.replace(b"tags: []", b"tags: [local]")})
    write(published, {"Notes/1.md": BASE.replace(b"tags: []", b"tags: [published]")})

    result = merge(late, published)

    assert result.state == "merged"
    content = snapshots.record((late / "Notes/1.md").read_bytes())
    assert content is not None
    assert content.fields["tags"] == ["published", "local"]
    assert not pending(late)


def test_failure_to_preserve_dropped_values_prevents_advancement(clones: tuple[Path, Path]) -> None:
    late, published = clones
    write(late, {"diagram.bin": b"\0late"})
    write(published, {"diagram.bin": b"\0published"})
    before = command(late, "rev-parse", "HEAD").strip()

    (late / ".git/record-merge-asks").write_text("journal unavailable", encoding="utf-8")
    with pytest.raises(FileExistsError):
        merge(late, published)

    assert command(late, "rev-parse", "HEAD").strip() == before
    assert (late / "diagram.bin").read_bytes() == b"\0late"


def test_delete_against_edit_refuses_to_leave_a_link_to_the_deleted_record(clones: tuple[Path, Path]) -> None:
    late, published = clones
    write(late, {"Notes/1.md": BASE.replace(b"Plan", b"Late plan"), "Notes/2.md": BASE + b"[[note/1]]\n"})
    write(published, {"Notes/1.md": None})
    result = merge(late, published)

    assert result.state == "merged"
    assert not (late / "Notes/1.md").exists()
    assert not (late / "Notes/2.md").exists()
    assert any(notice.content == BASE + b"[[note/1]]\n" for pending in pending(late) for notice in pending.notices)
    assert not (late / ".git/MERGE_HEAD").exists()


def test_settings_changed_on_both_sides_need_the_owner_even_if_git_merges_cleanly(clones: tuple[Path, Path]) -> None:
    late, published = clones
    write(late, {".a2kay/ontology/note.yml": _SCHEMA.replace("name: note", "name: note\ngroup: demo").encode()})
    write(published, {".a2kay/ontology/note.yml": (_SCHEMA + "guidance: Demo notes\n").encode()})
    before = snapshots.snapshot(late, "HEAD", os.environ)

    result = merge(late, published)

    assert result.state == "conflict"
    assert snapshots.snapshot(late, "HEAD", os.environ) == before
    assert (late / ".git/record-merge-owner").exists()
    assert not (late / ".git/MERGE_HEAD").exists()


def test_a_failed_advance_preserves_values_without_changing_the_checkout(clones: tuple[Path, Path]) -> None:
    late, published = clones
    write(late, {"diagram.bin": b"\0late"})
    write(published, {"diagram.bin": b"\0published", "incoming.txt": b"published file"})
    before = command(late, "rev-parse", "HEAD").strip()
    (late / ".git/info").mkdir(exist_ok=True)
    (late / ".git/info/exclude").write_text("incoming.txt\n", encoding="utf-8")
    (late / "incoming.txt").write_bytes(b"local file")
    with pytest.raises(git.GitError, match="would be overwritten"):
        merge(late, published)

    assert command(late, "rev-parse", "HEAD").strip() == before
    assert (late / "diagram.bin").read_bytes() == b"\0late"
    assert (late / "incoming.txt").read_bytes() == b"local file"
    assert pending(late)[0].notices[0].content == b"\0late"
    assert not (late / ".git/MERGE_HEAD").exists()


@pytest.mark.parametrize("mode_side", ["base", "late", "published", "remove-late", "remove-published"])
def test_executable_modes_survive_content_resolution(clones: tuple[Path, Path], mode_side: str) -> None:
    late, published = clones
    if mode_side == "base" or mode_side.startswith("remove-"):
        (late / "Notes/1.md").chmod(0o755)
        (late / "diagram.bin").chmod(0o755)
        write(late, {})
        command(late, "push", "-q")
        command(published, "pull", "-q")
    write(late, {"Notes/1.md": BASE.replace(b"Plan", b"Late plan")})
    if mode_side != "base":
        repo = late if mode_side.endswith("late") else published
        (repo / "Notes/1.md").chmod(0o644 if mode_side.startswith("remove-") else 0o755)
        write(repo, {})
    write(published, {"Notes/1.md": BASE.replace(b"Harbor", b"Pier")})

    result = merge(late, published)

    assert result.state == "merged", result.error
    assert (late / "Notes/1.md").read_bytes() == BASE.replace(b"Plan", b"Late plan").replace(b"Harbor", b"Pier")
    assert bool((late / "Notes/1.md").stat().st_mode & 0o111) == (not mode_side.startswith("remove-"))
    assert command(late, "ls-tree", "HEAD", "Notes/1.md").startswith("100644" if mode_side.startswith("remove-") else "100755")
    if mode_side == "base":
        assert command(late, "ls-tree", "HEAD", "diagram.bin").startswith("100755")
    assert not command(late, "status", "--porcelain")


@pytest.mark.parametrize("principal", ["cli", "job:demo"])
@pytest.mark.parametrize("symlink", [False, True])
def test_competing_modes_keep_published_and_ask_only_for_a_lost_person_change(
    clones: tuple[Path, Path],
    principal: str,
    symlink: bool,
) -> None:
    late, published = clones
    if symlink:
        (late / "manual.pdf").symlink_to("diagram.bin")
    else:
        (late / "manual.pdf").write_bytes(b"\0manual")
        (late / "manual.pdf").chmod(0o755)
    write(late, {}, principal=principal)
    write(published, {"manual.pdf": b"\0manual"})

    result = merge(late, published)

    assert result.state == "merged", result.error
    assert not (late / "manual.pdf").is_symlink()
    assert command(late, "ls-tree", "HEAD", "manual.pdf").startswith("100644")
    assert (late / "manual.pdf").read_bytes() == b"\0manual"
    assert all("~" not in path for path in command(late, "ls-tree", "-r", "--name-only", "HEAD").splitlines())
    asks = [notice for pending in pending(late) for notice in pending.notices]
    assert bool(asks) == (principal == "cli")
    if asks:
        assert asks[0].field == "mode"
        assert asks[0].model_dump()["mode"] == ("120000" if symlink else "100755")
        assert asks[0].content == (b"diagram.bin" if symlink else b"\0manual")
    assert not command(late, "status", "--porcelain")


def test_unchanged_symlinks_and_submodules_survive_record_resolution(clones: tuple[Path, Path]) -> None:
    late, published = clones
    (late / "shortcut").symlink_to("diagram.bin")
    write(late, {})
    sha = command(late, "rev-parse", "HEAD").strip()
    command(late, "update-index", "--add", "--cacheinfo", f"160000,{sha},module")
    command(late, "-c", "user.name=Demo", "-c", "user.email=demo@example.invalid", "commit", "-qm", "module")
    command(late, "push", "-q")
    command(published, "pull", "-q")
    for repo in (late, published):
        (repo / "module").mkdir(exist_ok=True)
    write(late, {"Notes/1.md": BASE.replace(b"Plan", b"Late plan")})
    write(published, {"Notes/1.md": BASE.replace(b"Harbor", b"Pier")})
    assert command(late, "ls-tree", "HEAD", "module").startswith("160000")

    result = merge(late, published)

    assert result.state == "merged", result.error
    assert (late / "shortcut").is_symlink()
    assert command(late, "ls-tree", "HEAD", "module").startswith(f"160000 commit {sha}")


@pytest.mark.parametrize("container", [False, True])
@pytest.mark.parametrize("moving", ["published", "late", "both"])
def test_moves_merge_into_one_committed_identity(clones: tuple[Path, Path], container: bool, moving: str) -> None:
    late, published = clones
    suffix = "/README.md" if container else ".md"
    old = "Notes/original" + suffix
    sent = "Notes/published" + suffix if moving != "late" else old
    unsent = "Notes/local" + suffix if moving != "published" else old
    destination = sent if sent != old else unsent
    schema = _SCHEMA.replace("type: number", "type: given").replace("Notes/{id}.md", "Notes/{slug}" + suffix)
    if container:
        schema = schema.replace("shape: leaf", "shape: container")
    data = BASE.replace(b"title:", b"type: note\nid: 1\ntitle:")

    def files(path: str, content: bytes) -> dict[str, bytes]:
        root = path.removesuffix(suffix)
        attachment = root + ("/attachments" if container else ".attachments") + "/chart.bin"
        out = {path: content, attachment: b"\0chart"}
        if container:
            out[root + "/tasks/2.md"] = content.replace(b"type: note", b"type: task").replace(b"id: 1", b"id: 2")
        return out

    initial = files(old, data)
    task_schema = b"name: task\nwhen_to_use: Demo tasks\nid: {type: number}\nfile_pattern: '{parent_path}/tasks/{id}.md'\nshape: leaf\n"
    write(late, {".a2kay/ontology/note.yml": schema.encode(), ".a2kay/ontology/task.yml": task_schema, "Notes/1.md": None, **initial})
    (late / old).chmod(0o755)
    write(late, {})
    command(late, "push", "-q")
    command(published, "pull", "-q")
    for repo, path, content in ((published, sent, data.replace(b"Harbor", b"Pier")), (late, unsent, data.replace(b"Plan", b"Late plan"))):
        write(repo, {**dict.fromkeys(initial), **files(path, content)})
        (repo / path).chmod(0o755)
        if path != old:
            write(repo, {})

    result = merge(late, published)

    assert result.state == "merged", result.error
    final = snapshots.snapshot(late, "HEAD", os.environ)
    assert all("~" not in path for path in command(late, "ls-tree", "-r", "--name-only", "HEAD").splitlines())
    assert all(marker not in data for data in final.values() for marker in (b"<<<<<<<", b"=======", b">>>>>>>"))
    expected = files(destination, data.replace(b"Harbor", b"Pier").replace(b"Plan", b"Late plan"))
    assert {p: v for p, v in final.items() if p.startswith("Notes/")} == expected
    assert command(late, "ls-tree", "HEAD", destination).startswith("100755")
    assert not command(late, "status", "--porcelain")
    if moving == "both":
        assert any(n.field == "path" and unsent in n.reason for pending in pending(late) for n in pending.notices)


def counted[**P, R](monkeypatch: pytest.MonkeyPatch, owner: object, name: str, real: Callable[P, R]) -> list[int]:
    calls: list[int] = []
    own_thread = get_ident()

    def counting(*args: P.args, **kwargs: P.kwargs) -> R:
        if get_ident() == own_thread:
            calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(owner, name, counting)
    return calls


@pytest.mark.parametrize("unchanged", [0, 150])
def test_failed_ask_commits_keep_the_journal_and_retry_without_duplicate_asks(
    clones: tuple[Path, Path], unchanged: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    late, published = clones
    if unchanged:
        write(late, {f"Notes/{i + 2}.md": BASE + f"Unrelated {i}\n".encode() for i in range(unchanged)})
        command(late, "push", "-q")
        command(published, "pull", "-q")
    write(late, {"diagram.bin": b"\0late"})
    write(published, {"diagram.bin": b"\0published"})
    assert merge(late, published).state == "merged"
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
                write(late, {}, principal="sync")
            return DirtyResult(commit=None if self.refused else git.head(late, ambient=os.environ))

    history = History()
    journal_path = next((late / ".git/record-merge-asks").glob("*.json"))
    journal = journal_path.read_bytes()
    parsed = counted(monkeypatch, snapshots, "record", snapshots.record)
    with pytest.raises(ValueError, match="not committed"):
        asyncio.run(file_pending(late, Asks(), history))
    assert 0 < len(parsed) < 20
    assert pending(late)[0].notices[0].content == b"\0late"
    history.refused = False
    asyncio.run(file_pending(late, Asks(), history))
    committed = command(late, "rev-parse", "HEAD")
    journal_path.write_bytes(journal)
    asyncio.run(file_pending(late, Asks(), history))

    assert len(creates) == 1
    assert command(late, "rev-parse", "HEAD") == committed
    assert not pending(late)


_UNCHANGED_TASK_LINKS = b"---\ntitle: Unchanged holder\n---\nShared [[task/1]]. Forward [[task/2]].\n"
_EXISTING_TASK_LINKS = b"---\ntitle: Existing holder\n---\nShared [[task/1]].\n"


@dataclass
class _TaskNumberTrial:
    replicas: dict[str, Path]
    published_side: str
    same_title: bool
    schemas: dict[str, EntityType] = field(default_factory=dict)
    originals: dict[str, bytes] = field(default_factory=dict)
    report: dict[str, object] = field(default_factory=dict)

    @property
    def numbers(self) -> dict[str, range]:
        return {"a": range(2, 3), "b": range(2, 3)}

    @property
    def order(self) -> tuple[str, str]:
        return self.published_side, "b" if self.published_side == "a" else "a"

    @property
    def unchanged(self) -> bytes:
        names = "" if self.same_title else "[[Commitment a-2]] [[Commitment b-2]]"
        return _UNCHANGED_TASK_LINKS + names.encode() + b"\n"

    def seed(self) -> None:
        bootstrap = files("a2kay.bootstrap")
        schema_files = {
            ".a2kay/ontology/task.yml": bootstrap.joinpath("plugins/kernel/ontology/task.yml")
            .read_bytes()
            .replace(b"fields:\n", b"fields:\n  - {name: statements, type: 'set[statement]'}\n", 1),
            ".a2kay/ontology/excerpt.yml": bootstrap.joinpath("plugins/kernel/ontology/excerpt.yml").read_bytes(),
            ".a2kay/ontology/ask.yml": bootstrap.joinpath("core/ontology/ask.yml").read_bytes(),
            ".a2kay/ontology/trial.yml": _TASK_HOLDER,
            ".a2kay/ontology/statement.yml": Path("tests/fixture_kinds/statement.yml").read_bytes(),
        }
        self.schemas = snapshots.ontology(schema_files).schemas
        shared: dict[str, bytes | None] = {
            **schema_files,
            "Tasks/0001-shared.md": b"---\nid: 1\ntype: task\ntitle: Shared baseline\n---\nShared task.\n",
            "Trials/unchanged.md": self.unchanged,
            **{f"Trials/edited-{side}.md": _EXISTING_TASK_LINKS for side in self.replicas},
        }
        write(self.replicas["a"], shared)
        command(self.replicas["a"], "push", "-q")
        command(self.replicas["b"], "pull", "-q")
        for side, vault in self.replicas.items():
            changes: dict[str, bytes | None] = dict(_task_holders(side, self.numbers[side], same_title=self.same_title))
            for number in self.numbers[side]:
                path, data, binary = _task_document(side, number, self.same_title)
                changes[path] = data
                changes[f"{attachments_dir(Path(path))}/receipt.bin"] = binary
                self.originals[f"{side}-{number}"] = binary
            write(vault, changes)
            with GraphStore.open(vault.parent / f"task-graph-{side}.sqlite") as graph:
                index_vault(vault, self.schemas, graph)
        self.report.update(published=self.published_side, same_title=self.same_title)

    def sync(self) -> list[str]:
        engines = {
            side: HistorySync(vault, instance=f"kay-demo-{side}", status_path=vault.parent / f"status-{side}.json")
            for side, vault in self.replicas.items()
        }
        outcomes = []
        for side in (*self.order, *self.order):
            result = asyncio.run(engines[side].sync())
            outcomes.append((side, result.state, result.merge))
            assert result.state == "ok", (side, result)
        before = {side: command(vault, "rev-parse", "HEAD").strip() for side, vault in self.replicas.items()}
        for side in self.order:
            result = asyncio.run(engines[side].sync())
            outcomes.append((side, result.state, result.merge))
            assert result.state == "ok", (side, result)
        after = {side: command(vault, "rev-parse", "HEAD").strip() for side, vault in self.replicas.items()}
        self.report.update(syncs=outcomes, heads_before_third=before, heads_after_third=after)
        problems = []
        if before != after or len(set(after.values())) != 1:
            problems.append(f"third round changed HEAD or replicas differ: {before} -> {after}")
        inventories = {side: snapshots.snapshot(vault, "HEAD", os.environ) for side, vault in self.replicas.items()}
        if inventories["a"] != inventories["b"]:
            problems.append("replicas have different committed bytes")
        return problems

    def inspect(self, replica: str) -> list[str]:
        vault = self.replicas[replica]
        problems: list[str] = []
        with GraphStore.open(vault.parent / f"task-graph-{replica}.sqlite") as graph:
            index_vault(vault, self.schemas, graph, changed_only=True)
            tasks = [node for node in graph.all_nodes(visibility=FULL) if node.type == "task"]
            identified = {}
            for node in tasks:
                match = re.search(r"Identity ([ab]-[0-9]+)\.", (vault / node.path).read_text()) if node.path else None
                if match is not None:
                    identified[match[1]] = node
            self.report[f"{replica}_tasks"] = {marker: {"id": node.id, "path": node.path} for marker, node in identified.items()}
            if len(tasks) != len(self.originals) + 1 or set(identified) != set(self.originals):
                missing = sorted(self.originals.keys() - identified.keys())
                problems.append(f"expected {len(self.originals) + 1} tasks, got {len(tasks)}; missing {missing}")
            if len({node.id for node in tasks}) != len(tasks):
                problems.append("duplicate task ids")
            for marker, node in identified.items():
                problems.extend(self.task_problems(marker, node, vault, graph))
            problems.extend(self.derived_inventory_problems(identified, graph))
            for side in self.replicas:
                problems.extend(self.holder_problems(side, identified, graph, vault))
            problems.extend(self.unchanged_problems(vault, graph, identified))
            self.report[f"{replica}_broken_refs"] = [str(ref) for ref in graph.broken_refs()]
            if graph.broken_refs():
                problems.append(f"broken graph references: {graph.broken_refs()}")
        if command(vault, "status", "--porcelain"):
            problems.append("dirty worktree after sync")
        if pending(vault):
            problems.append("task bytes were held in merge notices instead of live records")
        return [f"{replica}: {problem}" for problem in problems]

    def derived_inventory_problems(self, identified: dict[str, Node], graph: GraphStore) -> list[str]:
        expected = {inline_uri("statement", node.uri, f"Identity claim {marker}") for marker, node in identified.items()} | {
            inline_uri("statement", f"kay://entity/trial/{side}", f"Claim {side}") for side in self.replicas
        }
        actual = {node.uri for node in graph.all_nodes(visibility=FULL) if node.type == "statement"}
        return [f"derived inventory differs: missing {expected - actual}, stale {actual - expected}"] if actual != expected else []

    def task_problems(self, marker: str, node: Node, vault: Path, graph: GraphStore) -> list[str]:
        problems = []
        side, number = marker.split("-")
        if side == self.published_side and node.id != number:
            problems.append(f"published {marker} changed id to {node.id}")
        if (
            side != self.published_side
            and int(number) in self.numbers[self.published_side]
            and int(node.id) <= max(numbers.stop - 1 for numbers in self.numbers.values())
        ):
            problems.append(f"colliding {marker} was not assigned a fresh id: {node.id}")
        assert node.path is not None
        doc = frontmatter_io.parse((vault / node.path).read_text())
        if str(doc.frontmatter.get("id")) != node.id:
            problems.append(f"{node.path} frontmatter id differs from path id")
        problems.extend(self.attachment_problems(marker, node, vault, doc))
        self_targets = {edge.target_uri for edge in graph.outgoing(node.uri) if edge.edge_type == "mention"}
        if not {node.uri, "kay://entity/task/1"} <= self_targets:
            problems.append(f"{marker} self/shared body links incorrect: {self_targets}")
        problems.extend(self.derived_problems(graph, node.uri, f"Identity claim {marker}", node.uri))
        return problems

    def attachment_problems(self, marker: str, node: Node, vault: Path, doc: frontmatter_io.Document) -> list[str]:
        problems = []
        assert node.path is not None
        binary = self.originals[marker]
        attachment = vault / attachments_dir(Path(node.path)) / "receipt.bin"
        if not attachment.exists() or attachment.read_bytes() != binary:
            problems.append(f"{marker} lost or swapped attachment {attachment}")
        metadata_list = doc.frontmatter["attachments"]
        assert isinstance(metadata_list, list)
        assert isinstance(metadata_list[0], dict)
        metadata = metadata_list[0]
        if metadata["sha256"] != sha256(binary).hexdigest() or metadata["size"] != len(binary):
            problems.append(f"{marker} attachment metadata differs")
        receipt = re.search(r"\[Receipt\]\(([^)]+)\)", doc.body)
        relative = receipt[1] if receipt is not None else "missing-receipt-link"
        linked = vault / Path(node.path).parent / relative
        if not linked.is_file():
            problems.append(f"{node.path} Receipt link breaks: {relative}")
        elif linked.read_bytes() != binary:
            problems.append(f"{node.path} Receipt link points to another task: {relative}")
        return problems

    def holder_problems(self, side: str, identified: dict[str, Node], graph: GraphStore, vault: Path) -> list[str]:
        problems = []
        wanted = {identified[f"{side}-{i}"].uri for i in self.numbers[side] if f"{side}-{i}" in identified}
        holder_uri = f"kay://entity/trial/{side}"
        ask_uri = f"kay://entity/ask/{10 if side == 'a' else 20}"
        for uri, name in (
            (holder_uri, "related"),
            (holder_uri, "mention"),
            (f"kay://entity/trial/edited-{side}", "mention"),
            (ask_uri, "about"),
            (ask_uri, "mention"),
        ):
            actual = {edge.target_uri for edge in graph.outgoing(uri) if edge.edge_type == name}
            expected = wanted | ({"kay://entity/task/1"} if "edited-" in uri else set())
            if actual != expected:
                problems.append(f"{uri} {name}: expected {sorted(expected)}, got {sorted(str(v) for v in actual)}")
        if f"{side}-2" in identified:
            first_uri = identified[f"{side}-2"].uri
            problems.extend(self.holder_attachment_problems(side, vault))
            actual = {edge.target_uri for edge in graph.outgoing(holder_uri) if edge.edge_type == "derived_from"}
            if actual != {first_uri}:
                problems.append(f"{holder_uri} derived_from: expected {first_uri}, got {actual}")
            problems.extend(self.derived_problems(graph, holder_uri, f"Claim {side}", first_uri))
        return problems

    def holder_attachment_problems(self, side: str, vault: Path) -> list[str]:
        text = (vault / f"Trials/{side}.md").read_text()
        receipt = re.search(r"!\[Receipt\]\(([^)]+)\)", text)
        assert receipt is not None
        linked = vault / "Trials" / receipt[1]
        if not linked.is_file() or linked.read_bytes() != self.originals[f"{side}-2"]:
            return [f"{side} holder attachment points to wrong or missing bytes"]
        return []

    @staticmethod
    def derived_problems(graph: GraphStore, owner: str, content: str, target: str) -> list[str]:
        problems = []
        uri = inline_uri("statement", owner, content)
        derived = graph.get_node(uri)
        if derived is None or derived.derived_from != owner:
            problems.append(f"derived record lost or has wrong owner: {uri}")
        for name, expected in (("link", target), ("evidence", "kay://entity/task/1" if owner.startswith("kay://entity/task/") else target)):
            actual = {edge.target_uri for edge in graph.outgoing(uri) if edge.edge_type == name}
            if actual != {expected}:
                problems.append(f"{uri} {name}: expected {expected}, got {actual}")
        return problems

    def unchanged_problems(self, vault: Path, graph: GraphStore, identified: dict[str, Node]) -> list[str]:
        problems = []
        if (vault / "Trials/unchanged.md").read_bytes() != self.unchanged:
            problems.append("unchanged holder was rewritten")
        actual = {edge.target_uri for edge in graph.outgoing("kay://entity/trial/unchanged") if edge.edge_type == "mention"}
        expected = {"kay://entity/task/1", "kay://entity/task/2"} | {
            identified[f"{side}-2"].uri for side in self.replicas if f"{side}-2" in identified and not self.same_title
        }
        if actual != expected:
            problems.append(f"unchanged holder has wrong targets: {actual}")
        return problems


@pytest.mark.parametrize("published_side", ["a", "b"])
@pytest.mark.parametrize("same_title", [False, True], ids=["distinct-titles", "same-title"])
def test_concurrent_task_numbers_preserve_every_identity_and_link_on_both_servers(
    clones: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, published_side: str, same_title: bool
) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MERGE", "records")
    trial = _TaskNumberTrial(dict(zip(("a", "b"), clones, strict=True)), published_side, same_title)
    trial.seed()
    problems = trial.sync()
    for replica in trial.replicas:
        problems.extend(trial.inspect(replica))
    trial.report["problems"] = problems
    report_path = clones[0].parent / "task-number-rehearsal.json"
    report_path.write_text(json.dumps(trial.report, indent=2) + "\n")
    assert not problems, f"Report: {report_path}\n" + "\n".join(problems)


def test_merge_notices_references_when_218_records_are_retired_in_one_commit(clones: tuple[Path, Path]) -> None:
    late, published = clones
    retired = {f"Notes/{number}.md": BASE.replace(b"Harbor", f"Harbor {number}".encode()) for number in range(2, 220)}
    retired["Notes/4.md"] = retired["Notes/4.md"].replace(b"tags: []", b"aliases: [Berth]")
    write(late, retired)
    command(late, "push", "-q")
    command(published, "pull", "-q")
    holders = {
        "Notes/300.md": BASE + b"[[note/0002#Plan|shown name]]\n",
        "Notes/301.md": BASE + b"[[Harbor 3]]\n",
        "Notes/302.md": BASE + b"[[Berth]]\n",
    }
    write(late, holders)
    write(published, {**dict.fromkeys(retired), ".a2kay/retired-ids.json": b'{"note":219}\n'})
    command(published, "push", "-q")
    command(late, "fetch", "-q")

    result = adapter.merge(late, "origin/main")

    assert result.state == "merged", result.error
    assert all(not (late / path).exists() for path in retired)
    notices = [notice for waiting in pending(late) for notice in waiting.notices]
    assert all(any(notice.path == path and notice.content == content for notice in notices) for path, content in holders.items())
    assert json.loads((late / ".a2kay/retired-ids.json").read_bytes()) == {"note": 219}


def test_deadline_cannot_interrupt_commit_or_advance(clones: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    late, published = clones
    write(late, {"Notes/1.md": BASE.replace(b"Plan", b"Late plan")})
    write(published, {"Notes/1.md": BASE.replace(b"Harbor", b"Pier")})
    now = [0.0]
    real = adapter.commit_merge

    def commit(*args: Any, **kwargs: Any) -> str:
        now[0] = limits.MERGE_SECONDS + 1
        return real(*args, **kwargs)

    monkeypatch.setattr(limits, "monotonic", lambda: now[0])
    monkeypatch.setattr(adapter, "commit_merge", commit)
    result = merge(late, published)
    assert result.state == "merged", result.error
