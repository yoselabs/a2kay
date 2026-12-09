"""The importer in-process: a conversation per human-started session, updated when it grows, none for a program's."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

import pytest
from any_objectstore import LocalStore

from a2kay.packs.agent_sessions import importer
from a2kay.packs.agent_sessions.archive import run_archive
from a2kay.packs.agent_sessions.config import ArchiveConfig, SourceEntry, StoreConfig
from a2kay.packs.agent_sessions.discover import discover_sessions
from a2kay.packs.agent_sessions.importer import ImportAbortedError, run_import
from tests.packs.agent_sessions._tree import SLUG, codex_id, write_codex

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.jobsdk import JobCtx


class _MissingError(Exception):
    code = "not_found"


class _Vault:
    """Just enough of a job's ctx: ``read`` / ``create`` / ``update`` over a dict."""

    def __init__(self) -> None:
        self.entities: dict[str, SimpleNamespace] = {}
        self.updates = 0

    def read(self, *, ref: str, section: str | None = None) -> SimpleNamespace:
        if ref not in self.entities:
            raise _MissingError(ref)
        held = self.entities[ref]
        if section == "*":
            return held
        part = SimpleNamespace(version=held.meta.version + "~part")  # a part read, as the real vault gives
        return SimpleNamespace(**{**vars(held), "meta": part})

    def create(self, *, type_: str, id_: str, title: str, fields: dict[str, object], body: str) -> None:
        ref = f"{type_}/{id_}"
        self.entities[ref] = SimpleNamespace(ref=ref, title=title, fields=dict(fields), body=body, meta=SimpleNamespace(version="v1"))

    def update(self, *, ref: str, version: str, body: str, fields: dict[str, object] | None = None) -> None:
        held = self.entities[ref]
        assert not version.endswith("~part"), "a whole body needs a whole read"
        assert version == held.meta.version
        held.fields.update(fields or {})
        held.body = body
        held.meta.version += "+"
        self.updates += 1


def _line(text: str, at: str, *, entrypoint: str = "cli", cwd: str = "/work/acme") -> str:
    return (
        json.dumps({"type": "user", "entrypoint": entrypoint, "cwd": cwd, "timestamp": at, "message": {"role": "user", "content": text}})
        + "\n"
    )


def _session(home: Path, sid: str, *lines: str) -> Path:
    path = home / "projects" / SLUG / f"{sid}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(lines), encoding="utf-8")
    return path


class _World:
    def __init__(self, tmp_path: Path, projects: dict[str, str] | None = None, sources: list[SourceEntry] | None = None) -> None:
        self.home, self.state, self.codex = tmp_path / "h", tmp_path / "state", tmp_path / "codex"
        self.store = LocalStore(tmp_path / "store")
        self.vault = _Vault()
        self.config = ArchiveConfig(
            claude_home=self.home,
            desktop_dir=tmp_path / "none",
            state_dir=self.state,
            store=StoreConfig(kind="local", path=tmp_path / "store"),
            projects={} if projects is None else projects,
            sources=[] if sources is None else sources,
        )

    def run(self, *, archive: bool = True):  # type: ignore[no-untyped-def]
        sessions = discover_sessions(claude_home=self.home, desktop_dir=None, seed_dir=None, codex_home=self.codex)
        if archive:
            run_archive(sessions, store=self.store, state_dir=self.state, batch=200)
        return run_import(sessions, ctx=cast("JobCtx", self.vault), store=self.store, config=self.config, state_dir=self.state)


def test_a_human_session_becomes_one_conversation_pointing_at_its_archive(tmp_path: Path) -> None:
    world = _World(tmp_path, projects={"/work/acme": "project/acme"})
    _session(world.home, "s-1", _line("Fix the build", "2026-11-20T03:03:48.287Z"))

    report = world.run()

    conversation = world.vault.entities["conversation/2026-11-20_03-03-48Z"]
    (record,) = conversation.fields["records"]
    assert report.imported == 1
    assert conversation.fields["thread"] == "s-1"
    assert conversation.fields["projects"] == ["[[project/acme]]"]
    assert (record["stored"], record["kind"]) == (False, "chat")
    assert record["locator"].startswith("file://") and record["locator"].endswith(f"{record['sha256']}.tar.zst")
    assert world.store.exists(f"snapshots/{record['sha256']}.tar.zst")


def test_sessions_that_open_alike_get_distinct_titles_and_injected_text_is_no_title(tmp_path: Path) -> None:
    world = _World(tmp_path)
    hook = "<system-reminder> You are operating in a git worktree.</system-reminder>"
    _session(world.home, "a", _line(hook, "2026-11-20T03:03:48Z"), _line("continue", "2026-11-20T03:03:50Z"))
    (world.home / "projects" / SLUG / "b.jsonl").write_text(_line("continue", "2026-11-20T04:00:00Z"), encoding="utf-8")

    world.run()

    titles = sorted(e.title for e in world.vault.entities.values())
    assert titles == ["continue (2026-11-20_03-03-48Z)", "continue (2026-11-20_04-00-00Z)"]


def test_link_markup_in_a_session_is_quoted_text_not_a_link(tmp_path: Path) -> None:
    world = _World(tmp_path)
    _session(world.home, "s-1", _line("See [the plan](docs/plan.md), [[type/id|x]] and [[[module]]] and [ [[x]]", "2026-11-20T03:03:48Z"))

    world.run()

    (conversation,) = world.vault.entities.values()
    for text in (conversation.title, conversation.body):
        assert "](" not in text
        assert "[[" not in text
    assert "|" not in conversation.title


def test_a_codex_session_a_person_started_becomes_a_conversation_on_the_codex_channel(tmp_path: Path) -> None:
    world = _World(tmp_path, projects={"/work/acme": "project/acme"})
    write_codex(world.codex, codex_id(1), prompts=("Draft the release notes", "Shorter"), archived=True)

    report = world.run()

    (conversation,) = world.vault.entities.values()
    assert report.imported == 1
    assert (conversation.fields["channel"], conversation.fields["thread"]) == ("Codex", codex_id(1))
    assert str(conversation.fields["started_at"]).startswith("2026-11-25T16:04:12")
    assert conversation.fields["projects"] == ["[[project/acme]]"]
    assert "Draft the release notes" in conversation.body
    assert "shell:" not in conversation.body  # tool calls stay in the archive
    assert "AGENTS.md" not in conversation.body  # injected context is not the person's turn


def test_a_codex_session_a_program_ran_files_nothing(tmp_path: Path) -> None:
    world = _World(tmp_path)
    write_codex(world.codex, codex_id(2), originator="codex_exec")
    write_codex(world.codex, codex_id(3), originator="Claude Code")

    report = world.run()

    assert (report.imported, report.machine) == (0, 2)
    assert world.vault.entities == {}


def test_a_program_driven_session_files_nothing(tmp_path: Path) -> None:
    world = _World(tmp_path)
    _session(world.home, "batch", _line("Encode", "2026-11-20T03:03:48Z", entrypoint="sdk-py"))

    report = world.run()

    assert (report.imported, report.machine) == (0, 1)
    assert world.vault.entities == {}


def test_a_grown_session_updates_the_same_conversation_and_keeps_every_snapshot(tmp_path: Path) -> None:
    world = _World(tmp_path)
    path = _session(world.home, "s-1", _line("first", "2026-11-20T03:03:48Z"))
    world.run()
    path.write_text(path.read_text() + _line("second", "2026-11-21T09:00:00Z"), encoding="utf-8")

    report = world.run()

    (conversation,) = world.vault.entities.values()
    assert (report.updated, report.imported) == (1, 0)
    assert conversation.fields["ended_at"] == "2026-11-21T09:00:00Z"
    assert conversation.fields["started_at"] == "2026-11-20T03:03:48Z"
    assert len(conversation.fields["records"]) == 2
    assert "2 turns are in the archive" in conversation.body


def test_a_second_run_with_nothing_new_touches_nothing(tmp_path: Path) -> None:
    world = _World(tmp_path)
    _session(world.home, "s-1", _line("first", "2026-11-20T03:03:48Z"))
    world.run()

    report = world.run()

    assert (report.imported, report.updated, report.already_imported) == (0, 0, 1)
    assert world.vault.updates == 0


def test_two_sessions_that_start_in_the_same_second_are_two_conversations(tmp_path: Path) -> None:
    world = _World(tmp_path)
    _session(world.home, "a", _line("one", "2026-11-20T03:03:48Z"))
    (world.home / "projects" / SLUG / "b.jsonl").write_text(_line("two", "2026-11-20T03:03:48Z"), encoding="utf-8")

    world.run()

    assert sorted(world.vault.entities) == ["conversation/2026-11-20_03-03-48Z", "conversation/2026-11-20_03-03-48Z-2"]


def test_a_session_not_archived_yet_waits(tmp_path: Path) -> None:
    world = _World(tmp_path)
    _session(world.home, "s-1", _line("first", "2026-11-20T03:03:48Z"))

    report = world.run(archive=False)

    assert (report.waiting, report.imported) == (1, 0)


def test_folders_no_project_claims_are_listed_with_their_count(tmp_path: Path) -> None:
    world = _World(tmp_path, projects={"/work/acme": "project/acme"})
    _session(world.home, "a", _line("one", "2026-11-20T03:03:48Z", cwd="/elsewhere"))
    (world.home / "projects" / SLUG / "b.jsonl").write_text(_line("two", "2026-11-20T04:00:00Z", cwd="/elsewhere"), encoding="utf-8")

    assert world.run().unmapped == {"/elsewhere": 2}


def test_a_vault_that_refuses_every_session_stops_the_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = _World(tmp_path)
    for i in range(6):
        (world.home / "projects" / SLUG).mkdir(parents=True, exist_ok=True)
        (world.home / "projects" / SLUG / f"s{i}.jsonl").write_text(_line("x", f"2026-11-2{i}T03:03:48Z"), encoding="utf-8")

    def refuse(**_: object) -> None:
        message = "vault is read-only"
        raise RuntimeError(message)

    monkeypatch.setattr(world.vault, "create", refuse)

    with pytest.raises(ImportAbortedError):
        world.run()


def test_one_session_id_on_two_machines_is_two_archives_and_one_conversation_with_two_records(tmp_path: Path) -> None:
    from a2kay.packs.agent_sessions.sources import discover_all  # noqa: PLC0415

    vm = tmp_path / "vm" / ".claude"
    world = _World(tmp_path, sources=[SourceEntry(path=tmp_path / "vm")], projects={"/work/acme": "project/acme"})
    line = _line("Fix the build", "2026-11-20T03:03:48.287Z")
    _session(world.home, "s-1", line)
    (vm / "projects" / SLUG).mkdir(parents=True)
    (vm / "projects" / SLUG / "s-1.jsonl").write_text(line, encoding="utf-8")
    sessions, _ = discover_all(world.config)

    run_archive(sessions, store=world.store, state_dir=world.state, batch=200)
    run_import(sessions, ctx=cast("JobCtx", world.vault), store=world.store, config=world.config, state_dir=world.state)

    (conversation,) = world.vault.entities.values()
    assert len(conversation.fields["records"]) == 2
    assert len({r["sha256"] for r in conversation.fields["records"]}) == 2
    assert len(list(world.store.list("sessions/vm/s-1/"))) == 1
    assert len(list(world.store.list("sessions/s-1/"))) == 1


def test_a_session_from_another_machine_is_not_matched_by_a_git_remote_of_this_one(tmp_path: Path) -> None:
    from a2kay.packs.agent_sessions.projects import project_for  # noqa: PLC0415

    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / ".git" / "config").write_text('[remote "origin"]\n\turl = git@github.com:acme/widgets.git\n', encoding="utf-8")
    mapping = {"github.com/acme/widgets": "project/widgets", "/home/robin/other": "project/other"}

    assert project_for(mapping, str(repo)) == "project/widgets"
    assert project_for(mapping, str(repo), local=False) is None
    assert project_for(mapping, "/home/robin/other/sub", local=False) == "project/other"


def _agent_line(text: str, at: str) -> str:
    return (
        json.dumps({"type": "assistant", "timestamp": at, "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}})
        + "\n"
    )


def _long_session(world: _World, sid: str = "s-1") -> Path:
    return _session(
        world.home,
        sid,
        _line("Fix the build", "2026-11-20T03:03:48Z"),
        _agent_line("Looking at the failing step.", "2026-11-20T03:04:00Z"),
        _line("middle question", "2026-11-20T03:05:00Z"),
        _agent_line("middle answer", "2026-11-20T03:06:00Z"),
        _agent_line("All green now.", "2026-11-20T03:07:00Z"),
    )


def test_the_conversation_body_is_a_stub_pointing_at_the_archive(tmp_path: Path) -> None:
    world = _World(tmp_path)
    _long_session(world)

    world.run()

    (conversation,) = world.vault.entities.values()
    assert "Fix the build" in conversation.body
    assert "All green now." in conversation.body
    assert "middle" not in conversation.body
    assert "5 turns are in the archive" in conversation.body
    assert conversation.fields["records"][0]["locator"] in conversation.body


def _stale(world: _World) -> dict[str, str]:
    """Every conversation's body as an older projection left it: the whole transcript, not the stub."""
    fresh = {ref: e.body for ref, e in world.vault.entities.items()}
    for e in world.vault.entities.values():
        e.body += "\n**Owner** `@999`\nthe whole old transcript\n"
    return fresh


def test_a_body_filed_by_an_older_projection_is_rewritten_once_with_its_records_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = _World(tmp_path)
    _long_session(world)
    monkeypatch.setattr(importer, "PROJECTION_VERSION", "p1")
    world.run()
    monkeypatch.undo()
    (held,) = world.vault.entities.values()
    records = list(held.fields["records"])
    fresh = _stale(world)

    first = world.run()
    second = world.run()

    assert {ref: e.body for ref, e in world.vault.entities.items()} == fresh
    assert held.fields["records"] == records
    assert (first.rewritten, first.updated, second.rewritten, world.vault.updates) == (1, 0, 0, 1)


def test_every_conversation_of_an_older_projection_is_requeued_and_drains_by_batch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = _World(tmp_path)
    for i in range(5):
        _session(world.home, f"s-{i}", _line("Fix the build", f"2026-11-2{i}T03:03:48Z"), _agent_line("ok", f"2026-11-2{i}T03:04:00Z"))
    monkeypatch.setattr(importer, "PROJECTION_VERSION", "p1")
    world.run()
    monkeypatch.undo()
    _stale(world)
    world.config = world.config.model_copy(update={"import_batch": 2})

    reports = [world.run() for _ in range(4)]

    assert [r.rewritten for r in reports] == [2, 2, 1, 0]
    assert [r.remaining for r in reports] == [3, 1, 0, 0]
    assert all("the whole old transcript" not in e.body for e in world.vault.entities.values())


def test_a_session_updated_twice_between_runs_is_imported_once(tmp_path: Path) -> None:
    world = _World(tmp_path)
    path = _long_session(world)
    world.run()
    for stamp in ("2026-11-21T09:00:00Z", "2026-11-22T09:00:00Z"):
        path.write_text(path.read_text() + _line("more", stamp), encoding="utf-8")

    report = world.run()

    assert (report.updated, report.imported, world.vault.updates) == (1, 0, 1)
