from __future__ import annotations

import os
from cProfile import Profile
from hashlib import sha256
from typing import TYPE_CHECKING

import pytest
from git_porcelain.testing import git as command

from a2kay.services.git_blobs import Blobs
from a2kay.services.history.sync import paths, recovery, snapshots
from a2kay.services.history.sync.selection import Selection
from tests.services.history.sync.test_adapter import BASE, merge, pending, write

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize("unchanged", [0, 150])
@pytest.mark.parametrize(
    "link",
    [
        b"about: ['kay://entity/note/1']",
        b"about:\n- note/1",
        b"about:\n- title: Harbor",
        b"about: [{ref: note/0001}]",
        b"shared: &target note/1\nabout: [*target]",
    ],
)
def test_deleted_record_reads_only_changed_records_and_link_holders(clones: tuple[Path, Path], unchanged: int, link: bytes) -> None:
    late, published = clones
    schema = (late / ".a2kay/ontology/note.yml").read_bytes().replace(b"fields:\n", b"fields:\n  - {name: about, type: 'set[link[any]]'}\n")
    fixtures = {f"Notes/{i + 100}.md": BASE + f"Unrelated {i}\n".encode() for i in range(unchanged)}
    holders = {
        "Notes/2.md": BASE + b"[[note/0001]]\n",
        "Notes/3.md": BASE.replace(b"tags: []", b"tags: []\nabout: ['note/1']"),
        "Notes/4.md": BASE + b"[[Harbor]]\n",
        "Notes/5.md": BASE.replace(b"tags: []", b"tags: []\n" + link),
    }
    write(late, {".a2kay/ontology/note.yml": schema, **fixtures, **holders})
    command(late, "push", "-q")
    command(published, "pull", "-q")
    write(late, {"Notes/1.md": BASE + b"Late edit\n", "Notes/80.md": BASE + b"Late unrelated\n"})
    write(published, {"Notes/1.md": None})
    command(published, "push", "-q")
    command(late, "fetch", "-q")
    base = command(late, "merge-base", "HEAD", "origin/main").strip()
    with Blobs(late, os.environ) as blobs:
        selected = Selection.load(late, (base, "origin/main", "HEAD", "HEAD"), blobs, os.environ)
        assert selected.selected == {"Notes/1.md", "Notes/80.md", *holders}
    with Profile() as observed:
        result = merge(late, published)
    calls = {entry.code: entry.callcount for entry in observed.getstats()}

    assert result.state == "merged", result.error
    assert calls[Blobs.read.__code__] < 100
    assert calls[snapshots.record.__code__] < 500
    assert not (late / "Notes/1.md").exists()
    assert all((late / path).read_bytes() == data for path, data in (fixtures | holders).items())
    assert (late / "Notes/80.md").read_bytes() == BASE + b"Late unrelated\n"


def test_recovery_indexes_each_record_once_and_connects_transitive_owners() -> None:
    schemas = snapshots.ontology(
        {".a2kay/ontology/note.yml": b"name: note\nwhen_to_use: Notes\nid: {type: number}\nfile_pattern: Notes/{id}.md\nshape: leaf\n"}
    ).schemas
    files = {f"Notes/{i}.md": BASE + f"[[note/{i + 1}]]\n".encode() for i in range(1, 151)}
    files["Notes/150.attachments/chart.bin"] = b"\0attachment"
    with Profile() as observed:
        grouped = recovery.groups((files, dict(files), dict(files)), schemas)
    calls = {entry.code: entry.callcount for entry in observed.getstats()}

    assert grouped == [set(files)]
    assert calls[snapshots.record.__code__] <= len(files)


@pytest.mark.parametrize(
    "case",
    ["plain", "writer", "binary", "links", "followup", "followup-attachment", "renumber", "attachment", "invalid-attachment", "rules"],
)
def test_record_clashes_preserve_late_bytes_and_sync_unrelated_records(
    clones: tuple[Path, Path], case: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    late, published = clones
    local, remote = _changes(case)
    if case == "plain":
        write(late, {"instructions.txt": b"Original instructions\n"})
        command(late, "push", "-q")
        command(published, "pull", "-q")
    if case.startswith("followup"):
        write(late, {"Notes/1.md": BASE + b"Job\n", "Notes/2.md": BASE}, principal="job:demo", run="demo-1", paid="no")
    monkeypatch.setenv("GIT_AUTHOR_DATE", "2026-12-29T12:00:00Z")
    write(late, {**local, "Notes/80.md": BASE + b"Local unrelated\n"}, principal="sync" if case == "writer" else "cli")
    monkeypatch.setenv("GIT_AUTHOR_DATE", "2026-12-29T14:00:00Z")
    write(published, {**remote, "Notes/90.md": BASE + b"Published unrelated\n"})

    result = merge(late, published)

    assert result.state == "merged", result.error
    final = snapshots.snapshot(late, "HEAD", os.environ)
    assert final["Notes/80.md"] == BASE + b"Local unrelated\n"
    assert final["Notes/90.md"] == BASE + b"Published unrelated\n"
    notices = [notice for pending in pending(late) for notice in pending.notices]
    for path, content in local.items():
        assert any(notice.path == path and notice.content == content for notice in notices), (path, notices)
        assert final.get(path) == remote.get(path, BASE if path == "Notes/1.md" else None)
    schemas = snapshots.ontology(final).schemas
    assert len(paths.identities(final, schemas)) == sum(snapshots.identity(p, d, schemas) is not None for p, d in final.items())
    assert all(marker not in data for data in final.values() for marker in (b"<<<<<<<", b"=======", b">>>>>>>"))
    assert not (late / ".git/record-merge-owner").exists()
    assert not command(late, "status", "--porcelain")


def _changes(case: str) -> tuple[dict[str, bytes], dict[str, bytes | None]]:
    simple: dict[str, tuple[dict[str, bytes], dict[str, bytes | None]]] = {
        "plain": ({"instructions.txt": b"Local instructions\n"}, {"instructions.txt": b"Published instructions\n"}),
        "binary": ({"Notes/1.md": b"\0local record"}, {"Notes/1.md": BASE + b"Published\n"}),
        "writer": ({"Notes/1.md": BASE + b"Unknown writer\n"}, {"Notes/1.md": BASE + b"Published\n"}),
        "followup": ({"Notes/2.md": BASE + b"Person's followup edit\n"}, {"Notes/1.md": BASE + b"Published\n"}),
        "followup-attachment": (
            {"Notes/2.md": BASE + b"Person's followup edit\n", "Notes/2.attachments/chart.bin": b"\0complete late attachment"},
            {"Notes/1.md": BASE + b"Published\n"},
        ),
        "rules": (
            {"Notes/1.md": BASE.replace(b"result: initial\n", b"")},
            {"Notes/1.md": BASE.replace(b"status: pending", b"status: done")},
        ),
    }
    if case in simple:
        return simple[case]
    if case == "links":
        return {"Notes/1.md": BASE + b"Local\n", "Notes/2.md": BASE + b"[[note/1]]\n"}, {"Notes/1.md": None}
    if case == "renumber":
        return {"Notes/2.md": BASE + b"Local [[2]]\n"}, {"Notes/2.md": BASE + b"Published\n"}
    if case in {"attachment", "invalid-attachment"}:
        metadata = (
            "attachments:\n  - name: chart.bin\n    sha256: "
            + sha256(b"\0local").hexdigest()
            + "\n    size: 6\n    role: source\n    media_type: application/octet-stream\n"
        ).encode()
        if case == "invalid-attachment":
            metadata = b"attachments: [invalid]\n"
        return (
            {"Notes/1.md": BASE.replace(b"tags: []\n", b"tags: []\n" + metadata), "Notes/1.attachments/chart.bin": b"\0local"},
            {"Notes/1.md": BASE.replace(b"Harbor", b"Published"), "Notes/1.attachments/chart.bin": b"\0published"},
        )
    raise AssertionError(case)


@pytest.mark.parametrize("case", ["container", "duplicate", "different-paths"])
def test_failed_numbering_preserves_complete_owned_files_and_continues_sync(clones: tuple[Path, Path], case: str) -> None:
    late, published = clones
    schema = "name: box\nwhen_to_use: Demo boxes\nid: {type: number}\nfile_pattern: Boxes/{id}.md\nshape: container\n"
    if case != "container":
        schema = schema.replace("type: number", "type: given").replace("Boxes/{id}.md", "Boxes/{slug}.md").replace("container", "leaf")
    write(late, {".a2kay/ontology/box.yml": schema.encode()})
    command(late, "push", "-q")
    command(published, "pull", "-q")
    data = b"---\ntype: box\nid: 1\ntitle: Local\n---\nComplete local body\n"
    local = {"Boxes/1.md": data, "Boxes/attachments/chart.bin": b"\0local attachment"}
    remote = {"Boxes/1.md": data.replace(b"Local", b"Published")}
    if case != "container":
        local = {"Boxes/late.md": data, "Boxes/late.attachments/chart.bin": b"\0local attachment"}
        remote = {"Boxes/published.md": data.replace(b"Local", b"Published")}
        if case == "duplicate":
            local["Boxes/duplicate.md"] = data + b"Another edit\n"
    write(late, {**local, "Notes/80.md": BASE + b"Local unrelated\n"})
    write(published, {**remote, "Notes/90.md": BASE + b"Published unrelated\n"})

    result = merge(late, published)

    assert result.state == "merged", result.error
    final = snapshots.snapshot(late, "HEAD", os.environ)
    notices = [notice for journal in pending(late) for notice in journal.notices]
    for path, content in local.items():
        assert any(notice.path == path and notice.content == content for notice in notices), (path, notices)
        assert final.get(path) == remote.get(path)
    assert final["Notes/80.md"] == BASE + b"Local unrelated\n"
    assert final["Notes/90.md"] == BASE + b"Published unrelated\n"
    assert paths.identities(final, snapshots.ontology(final).schemas)
    assert all(marker not in value for value in final.values() for marker in (b"<<<<<<<", b"=======", b">>>>>>>"))


@pytest.mark.parametrize("plain", [False, True])
def test_person_created_same_new_path_still_requires_the_owner(clones: tuple[Path, Path], plain: bool) -> None:
    late, published = clones
    if not plain:
        schema = (late / ".a2kay/ontology/note.yml").read_bytes().replace(b"type: number", b"type: given")
        write(late, {".a2kay/ontology/note.yml": schema})
        command(late, "push", "-q")
        command(published, "pull", "-q")
    path = "instructions.txt" if plain else "Notes/shared.md"
    write(late, {path: BASE + b"Local creation\n"})
    write(published, {path: BASE + b"Published creation\n"})
    before = command(late, "rev-parse", "HEAD")

    result = merge(late, published)

    assert result.state == "merged"
    assert command(late, "rev-parse", "HEAD") != before
    assert not (late / ".git/record-merge-owner").exists()


def test_job_only_plain_file_creation_does_not_require_the_owner(clones: tuple[Path, Path]) -> None:
    late, published = clones
    write(late, {"instructions.txt": b"Late job\n"}, principal="job:local", run="local-1")
    write(published, {"instructions.txt": b"Published job\n"}, principal="job:remote", run="remote-1")

    result = merge(late, published)

    assert result.state == "merged", result.error
    assert (late / "instructions.txt").read_bytes() == b"Published job\n"
    assert not pending(late)


@pytest.mark.parametrize("hand", [False, True])
def test_new_conversation_keeps_minutes_and_one_sided_fields(clones: tuple[Path, Path], hand: bool) -> None:
    late, published = clones
    schema = b"name: conversation\nwhen_to_use: Demo calls\nid: {type: given}\nfile_pattern: Conversations/{id}.md\nshape: leaf\n"
    write(late, {".a2kay/ontology/conversation.yml": schema})
    command(late, "push", "-q")
    command(published, "pull", "-q")
    path = "Conversations/demo.md"
    sent = b"---\ntitle: Demo\nsource: published\n---\n## Transcript\nPublished words.\n"
    unsent = b"---\ntitle: Demo\nminutes_ready: true\n---\n## Transcript\nOther words.\n## Minutes\nKeep the complete minutes.\n"
    write(late, {path: unsent, "Notes/80.md": BASE}, principal="fs" if hand else "job:minutes", run=None if hand else "late")
    write(published, {path: sent, "Notes/90.md": BASE}, principal="job:minutes", run="published")

    result = merge(late, published)

    assert result.state == "merged", result.error
    final = snapshots.snapshot(late, "HEAD", os.environ)
    assert b"Keep the complete minutes." in final[path]
    assert b"Published words." in final[path]
    assert b"minutes_ready: true" in final[path]
    assert b"source: published" in final[path]
    assert final["Notes/80.md"] == final["Notes/90.md"] == BASE
    notices = [notice for journal in pending(late) for notice in journal.notices]
    assert bool(notices) == hand
    if hand:
        assert any(notice.content == unsent for notice in notices)
    assert paths.identities(final, snapshots.ontology(final).schemas)
    assert all(marker not in value for value in final.values() for marker in (b"<<<<<<<", b"=======", b">>>>>>>"))
