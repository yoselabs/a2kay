from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import TYPE_CHECKING

import git_porcelain as git
import pytest
from git_porcelain.testing import git as command

from a2kay.core.writes.write_scope import WriteScope
from a2kay.services.git_blobs import Blobs
from a2kay.services.history import sync as history_sync
from a2kay.services.history.commits import GitHistory, recover_at_boot
from a2kay.services.history.sync import HistorySync, paths, recovery, snapshots
from a2kay.services.history.sync.selection import Selection
from tests.services.history.sync.test_adapter import BASE, counted, merge, pending, write
from tests.services.history.sync.test_reference_cache import ObservedBlobs

if TYPE_CHECKING:
    from pathlib import Path


def test_hundreds_of_deletions_select_holders_in_a_large_vault(clones: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    late, published = clones
    schema = (late / ".a2kay/ontology/note.yml").read_bytes().replace(b"fields:\n", b"fields:\n  - {name: about, type: 'set[link[any]]'}\n")
    records = {f"Notes/{number}.md": BASE.replace(b"Harbor", f"Harbor {number}".encode()) for number in range(2, 2302)}
    records["Notes/7.md"] = records["Notes/7.md"].replace(b"tags: []", b"aliases: [Berth]\nlegal_name: Zephyr Quay")
    holders = {
        "Notes/2400.md": BASE + b"[[note/0002#Plan|shown name]]\n",
        "Notes/2401.md": BASE.replace(b"tags: []", b'about: [{title: "Harbor\\x203"}]'),
        "Notes/2402.md": BASE.replace(b"tags: []", b"about:\n- title: >-\n    Harbor\n    4"),
        "Notes/2403.md": BASE.replace(b"tags: []", b"shared: &target note/0005\nabout: [*target]"),
        "Notes/2404.md": BASE + b"[[  Harbor 6  |label]]\n",
        "Notes/2405.md": BASE + b"[[Berth]]\n[[Zephyr Quay]]\n",
        "Notes/2406.md": BASE.replace(b"tags: []", b"about: [{ref: note/0008}]"),
        "Notes/2407.md": BASE.replace(b"tags: []", b'caption: "[[Harbor\\x209]]"'),
    }
    write(late, {".a2kay/ontology/note.yml": schema, **records, **holders})
    command(late, "push", "-q")
    command(published, "pull", "-q")
    base = command(late, "rev-parse", "HEAD").strip()
    write(published, {f"Notes/{number}.md": None for number in range(2, 302)})
    command(published, "push", "-q")
    command(late, "fetch", "-q")
    revisions = (base, "origin/main", "HEAD", "HEAD")
    with Blobs(late, os.environ) as blobs:
        selected = Selection.load(late, revisions, blobs, os.environ)
    assert set(holders) <= selected.selected
    assert "Notes/2000.md" not in selected.selected
    with ObservedBlobs(late, os.environ) as blobs:
        again = Selection.load(late, revisions, blobs, os.environ)
    assert again.selected == selected.selected
    assert not {selected.trees[0][path][1] for path in holders} & set(blobs.reads)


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
def test_deleted_record_reads_only_changed_records_and_link_holders(
    clones: tuple[Path, Path], unchanged: int, link: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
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
    reads = counted(monkeypatch, Blobs, "read", Blobs.read)
    parsed = counted(monkeypatch, snapshots, "record", snapshots.record)
    result = merge(late, published)

    assert result.state == "merged", result.error
    assert 0 < len(reads) < 100
    assert 0 < len(parsed) < 500
    assert not (late / "Notes/1.md").exists()
    assert all((late / path).read_bytes() == data for path, data in (fixtures | holders).items())
    assert (late / "Notes/80.md").read_bytes() == BASE + b"Late unrelated\n"


@pytest.mark.parametrize("linking", ["late", "published"])
@pytest.mark.parametrize("holder", ["edited", "new"])
def test_a_new_link_to_a_record_the_other_side_deletes_never_dangles(clones: tuple[Path, Path], linking: str, holder: str) -> None:
    late, published = clones
    if holder == "edited":
        write(late, {"Notes/2.md": BASE})
        command(late, "push", "-q")
        command(published, "pull", "-q")
    added = BASE + b"[[note/1]]\n"
    deleting, adding = (published, late) if linking == "late" else (late, published)
    write(adding, {"Notes/2.md": added})
    write(deleting, {"Notes/1.md": None})

    result = merge(late, published)

    assert result.state == "merged", result.error
    held = late / "Notes/2.md"
    assert not (held.exists() and b"[[note/1]]" in held.read_bytes() and not (late / "Notes/1.md").exists())
    if linking == "late":
        assert any(n.content == added for waiting in pending(late) for n in waiting.notices)


RETIRED = ".a2kay/retired-ids.json"


@pytest.mark.parametrize("seeded", [False, True])
def test_ids_retired_on_both_sides_are_all_kept(clones: tuple[Path, Path], seeded: bool) -> None:
    late, published = clones
    if seeded:
        write(late, {RETIRED: b'{"note": 3, "person": ["old"]}\n'})
        command(late, "push", "-q")
        command(published, "pull", "-q")
    write(published, {RETIRED: b'{"note": 9, "person": ["old", "sent"]}\n'})
    write(late, {RETIRED: b'{"note": 7, "person": ["late", "old"], "topic": ["gone"]}\n'})

    result = merge(late, published)

    assert result.state == "merged", result.error
    assert json.loads((late / RETIRED).read_bytes()) == {"note": 9, "person": ["late", "old", "sent"], "topic": ["gone"]}


@pytest.mark.parametrize("broken", ["published", "late", "base"])
def test_a_retired_ids_file_committed_with_markers_loses_no_id(clones: tuple[Path, Path], broken: str) -> None:
    late, published = clones
    marked = b'{\n<<<<<<< HEAD\n  "note": 4,\n=======\n  "note": 6,\n>>>>>>> origin/main\n  "topic": ["kept"]\n}\n'
    clean = b'{"note": 2, "topic": ["kept"]}\n'
    write(late, {RETIRED: marked if broken == "base" else clean})
    command(late, "push", "-q")
    command(published, "pull", "-q")
    write(published, {RETIRED: marked if broken == "published" else b'{"note": 5, "person": ["sent"], "topic": ["kept"]}\n'})
    write(late, {RETIRED: marked if broken == "late" else b'{"note": 3, "topic": ["kept", "late"]}\n'})

    result = merge(late, published)

    assert result.state == "merged", result.error
    held = json.loads((late / RETIRED).read_bytes())
    assert held["note"] == 6
    assert "kept" in held["topic"]


def test_an_unreadable_retired_ids_file_locks_with_its_name(clones: tuple[Path, Path]) -> None:
    late, published = clones
    write(published, {RETIRED: b'{"note": '})
    write(late, {RETIRED: b'{"note": 3}\n'})
    before = (late / RETIRED).read_bytes()

    result = merge(late, published)

    assert result.state == "conflict"
    assert RETIRED in (result.error or "")
    assert (late / RETIRED).read_bytes() == before


def test_renumbering_never_reuses_a_retired_number(clones: tuple[Path, Path]) -> None:
    late, published = clones
    write(published, {RETIRED: b'{"note": 5}\n', "Notes/2.md": BASE + b"Published\n"})
    write(late, {"Notes/2.md": BASE + b"Late\n"})

    result = merge(late, published)

    assert result.state == "merged", result.error
    assert (late / "Notes/6.md").read_bytes().endswith(b"Late\n")
    assert not (late / "Notes/3.md").exists()


def test_recovery_indexes_each_record_once_and_connects_transitive_owners(monkeypatch: pytest.MonkeyPatch) -> None:
    schemas = snapshots.ontology(
        {".a2kay/ontology/note.yml": b"name: note\nwhen_to_use: Notes\nid: {type: number}\nfile_pattern: Notes/{id}.md\nshape: leaf\n"}
    ).schemas
    files = {f"Notes/{i}.md": BASE + f"[[note/{i + 1}]]\n".encode() for i in range(1, 151)}
    files["Notes/150.attachments/chart.bin"] = b"\0attachment"
    parsed = counted(monkeypatch, snapshots, "record", snapshots.record)
    grouped = recovery.groups((files, dict(files), dict(files)), schemas)

    assert grouped == [set(files)]
    assert 0 < len(parsed) <= len(files)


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


def old_conversation_merge(
    clones: tuple[Path, Path], *, settings: bool = False, filtered: bool = False, colliding: bool = False
) -> tuple[Path, str]:
    late, published = clones
    schema = b"name: conversation\nwhen_to_use: Demo calls\nid: {type: given}\nfile_pattern: Conversations/{id}.md\nshape: leaf\n"
    write(late, {".a2kay/ontology/conversation.yml": schema})
    if filtered:
        write(late, {".gitattributes": b"*.md text eol=crlf\n"})
    command(late, "push", "-q")
    command(published, "pull", "-q")
    path = "Conversations/demo.md"
    if settings:
        write(late, {".a2kay/ontology/conversation.yml": schema + b"group: local\n"})
        write(published, {".a2kay/ontology/conversation.yml": schema + b"group: published\n"})
    write(late, {path: b"---\ntitle: Demo\n---\n## Minutes\nLocal minutes.\n"}, principal="job:minutes", run="late")
    write(late, {"Notes/80.md": BASE + b"Hand edit before merge\n"}, principal="fs")
    write(published, {path: b"---\ntitle: Demo\n---\n## Transcript\nPublished words.\n", "Notes/90.md": BASE})
    if colliding:
        write(late, {"Notes/2.md": BASE + b"Local creation\n"})
        write(published, {"Notes/2.md": BASE + b"Published creation\n"})
    command(published, "push", "-q")
    command(late, "fetch", "-q")
    result = git.RealRepo(late, ambient=os.environ).try_run(
        late, "-c", "user.name=Demo", "-c", "user.email=demo@example.invalid", "merge", "origin/main"
    )
    assert result.rc == 1
    assert b"<<<<<<<" in (late / path).read_bytes()
    return late, path


def merge_state(vault: Path, path: str) -> tuple[bytes, ...]:
    return tuple((vault / name).read_bytes() for name in (path, ".git/index", ".git/MERGE_HEAD", ".git/MERGE_MSG"))


def test_old_merge_preserves_git_checkout_filters(clones: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    vault, path = old_conversation_merge(clones, filtered=True)
    monkeypatch.setenv("A2KAY_SYNC_MERGE", "records")
    engine = HistorySync(vault, instance="kay-demo", status_path=vault.parent / "status.json")

    result = asyncio.run(engine.sync())

    assert result.state == "ok", result
    assert b"Local minutes." in (vault / path).read_bytes()
    assert b"Published words." in (vault / path).read_bytes()
    assert b"\r\n" in (vault / path).read_bytes()
    assert not command(vault, "status", "--porcelain")


def test_old_merge_preserves_an_uncommitted_renumber_destination(clones: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    vault, path = old_conversation_merge(clones, colliding=True)
    monkeypatch.setenv("A2KAY_SYNC_MERGE", "records")
    (vault / "Notes/3.md").write_bytes(b"Uncommitted text in the way\n")
    before = merge_state(vault, path)
    conflicted = (vault / "Notes/2.md").read_bytes()
    engine = HistorySync(vault, instance="kay-demo", status_path=vault.parent / "status.json")

    result = asyncio.run(engine.sync())

    assert result.state == "conflict"
    assert merge_state(vault, path) == before
    assert (vault / "Notes/2.md").read_bytes() == conflicted
    assert (vault / "Notes/3.md").read_bytes() == b"Uncommitted text in the way\n"
    assert "Notes/3.md" not in (engine.lock.message() or "")
    assert "2 file(s) affected" in (engine.lock.message() or "")


@pytest.mark.parametrize("finish", [False, True])
def test_sync_recovers_untouched_old_merge(clones: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, finish: bool) -> None:
    vault, path = old_conversation_merge(clones)
    (vault / "unrelated.txt").write_bytes(b"uncommitted unrelated text")
    (vault / "Notes/1.md").write_bytes(BASE + b"Uncommitted staged edit\n")
    command(vault, "add", "Notes/1.md")
    (vault / "Notes/1.md").write_bytes(BASE + b"Uncommitted unstaged edit\n")
    staged = command(vault, "show", ":Notes/1.md")
    monkeypatch.setenv("A2KAY_SYNC_MERGE", "records")
    engine = HistorySync(vault, instance="kay-demo", status_path=vault.parent / "status.json")

    result = asyncio.run(engine.sync(finish=finish))

    assert result.state == "ok", result
    assert result.merge == "merged"
    assert not engine.lock.locked()
    text = (vault / path).read_bytes()
    assert b"Local minutes." in text
    assert b"Published words." in text
    assert not any(marker in text for marker in (b"<<<<<<<", b"=======", b">>>>>>>"))
    assert (vault / "unrelated.txt").read_bytes() == b"uncommitted unrelated text"
    assert (vault / "Notes/80.md").read_bytes() == BASE + b"Hand edit before merge\n"
    assert (vault / "Notes/90.md").read_bytes() == BASE
    assert command(vault, "show", ":Notes/1.md") == staged
    assert (vault / "Notes/1.md").read_bytes() == BASE + b"Uncommitted unstaged edit\n"
    assert len(command(vault, "show", "-s", "--format=%P").split()) == 2


def test_sync_recovers_an_old_merge_stuck_on_retired_ids(clones: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    late, published = clones
    write(published, {RETIRED: b'{"note": 9}\n'})
    command(published, "push", "-q")
    write(late, {RETIRED: b'{"topic": ["gone"]}\n'})
    command(late, "fetch", "-q")
    with pytest.raises(AssertionError):
        command(late, "merge", "--no-edit", "origin/main")
    assert command(late, "diff", "--name-only", "--diff-filter=U").split() == [RETIRED]
    monkeypatch.setenv("A2KAY_SYNC_MERGE", "records")
    engine = HistorySync(late, instance="kay-demo", status_path=late.parent / "status.json")

    result = asyncio.run(engine.sync())

    assert result.state == "ok", result
    assert json.loads((late / RETIRED).read_bytes()) == {"note": 9, "topic": ["gone"]}


@pytest.mark.parametrize("edit", ["conflict", "resolved", "clean", "staged", "assumed", "staged-conflict", "settings", "off"])
def test_old_merge_refuses_to_discard_edits(clones: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, edit: str) -> None:
    vault, path = old_conversation_merge(clones, settings=edit == "settings")
    if edit in {"conflict", "resolved"}:
        (vault / path).write_bytes(b"Hand resolution\n" if edit == "resolved" else (vault / path).read_bytes() + b"Hand edit\n")
    if edit == "assumed":
        command(vault, "update-index", "--assume-unchanged", "Notes/90.md")
    if edit in {"clean", "staged", "assumed"}:
        (vault / "Notes/90.md").write_bytes(b"Hand edit to clean merge\n")
        if edit == "staged":
            command(vault, "add", "Notes/90.md")
    if edit == "staged-conflict":
        command(vault, "add", path)
    monkeypatch.setenv("A2KAY_SYNC_MERGE", "off" if edit == "off" else "records")
    before = merge_state(vault, path)
    head = command(vault, "rev-parse", "HEAD")
    engine = HistorySync(vault, instance="kay-demo", status_path=vault.parent / "status.json")

    result = asyncio.run(engine.sync())

    assert result.state == "conflict"
    assert engine.lock.locked()
    assert merge_state(vault, path) == before
    assert command(vault, "rev-parse", "HEAD") == head
    if edit not in {"off", "settings"}:
        assert "the owner can run" in (engine.lock.message() or "")


@pytest.mark.parametrize("crash", [False, True])
@pytest.mark.parametrize("phase", ["advance", "cleanup"])
def test_old_merge_advancement_can_be_recovered_after_interruption(
    clones: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, crash: bool, phase: str
) -> None:
    vault, path = old_conversation_merge(clones)
    monkeypatch.setenv("A2KAY_SYNC_MERGE", "records")
    before = merge_state(vault, path)
    engine = HistorySync(vault, instance="kay-demo", status_path=vault.parent / "status.json")
    (vault / "Notes/77.md").write_bytes(BASE + b"Uncommitted before recovery\n")

    class Crash(BaseException):
        pass

    active = True

    def interrupted(event: str, arguments: tuple[object, ...]) -> None:
        nonlocal active
        advancing = phase == "advance" and event == "subprocess.Popen" and "update-ref" in str(arguments[1])
        cleaning = phase == "cleanup" and event == "os.remove" and str(arguments[0]).endswith("/MERGE_MSG")
        if active and (advancing or cleaning):
            active = False
            raise Crash if crash else OSError("advance interrupted")

    sys.addaudithook(interrupted)
    try:
        if crash:
            with pytest.raises(Crash):
                asyncio.run(engine.sync())
        else:
            result = asyncio.run(engine.sync())
            assert result.state == ("conflict" if phase == "advance" else "ok")
            if phase == "advance":
                assert merge_state(vault, path) == before
    finally:
        active = False
    if crash:
        boot = asyncio.run(recover_at_boot(WriteScope(), GitHistory(vault)))
        assert boot.commit is None
    restarted = HistorySync(vault, instance="kay-demo", status_path=vault.parent / "status.json")
    result = asyncio.run(restarted.sync(finish=False))
    assert result.state == "ok", result
    assert not restarted.lock.locked()
    assert b"Local minutes." in (vault / path).read_bytes()
    assert b"Published words." in (vault / path).read_bytes()
    assert (vault / "Notes/77.md").read_bytes() == BASE + b"Uncommitted before recovery\n"


@pytest.mark.parametrize("periodic", [False, True])
def test_service_recovers_old_merge_at_startup_and_periodically(
    clones: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, periodic: bool
) -> None:
    vault, path = old_conversation_merge(clones)
    monkeypatch.setenv("A2KAY_SYNC_MERGE", "off" if periodic else "records")
    now = [datetime(2026, 12, 29, 12, tzinfo=UTC)]

    def clock() -> datetime:
        now[0] += timedelta(minutes=11)
        if periodic:
            monkeypatch.setenv("A2KAY_SYNC_MERGE", "records")
        return now[0]

    async def stop_after_merge() -> None:
        raise asyncio.CancelledError

    engine = HistorySync(vault, instance="kay-demo", status_path=vault.parent / "status.json", clock=clock, after_merge=stop_after_merge)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(history_sync.make_history_sync_service(engine)(None))

    assert not engine.lock.locked()
    assert b"Local minutes." in (vault / path).read_bytes()
    assert b"Published words." in (vault / path).read_bytes()
    assert b"<<<<<<<" not in (vault / path).read_bytes()
