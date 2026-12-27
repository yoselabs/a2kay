"""History outside a verb call: boot recovery, the watcher's batch, the daily sweep (D9, D20-D22)."""

from __future__ import annotations

import asyncio
import contextlib
import subprocess
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import TYPE_CHECKING

from git_porcelain.testing import git as _git

from a2kay.services.history.commits import recover_at_boot, sweep_workspace
from a2kay.services.history.sweep import make_workspace_sweep_service
from a2kay.services.history.watcher import make_fs_watcher_service
from tests._vault import init_and_build

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable
    from pathlib import Path

    import pytest

    from a2kay.app import Components


def _components(tmp_path: Path, name: str) -> Components:
    vault = tmp_path / "vault"
    vault.mkdir()
    _git(vault, "init", "-q", "-b", "main")
    c = init_and_build(name, vault_root=vault, config_root=tmp_path / "config")
    _git(vault, "add", "-A")
    _git(vault, "-c", "user.name=S", "-c", "user.email=s@example.com", "commit", "-qm", "bootstrap")
    return c


def _count(c: Components) -> int:
    return int(_git(c.layout.vault_root, "rev-list", "--count", "HEAD").strip())


def _subject(c: Components) -> str:
    return _git(c.layout.vault_root, "show", "-s", "--format=%s", "HEAD").strip()


def _files(c: Components) -> list[str]:
    return sorted(_git(c.layout.vault_root, "show", "--no-renames", "--name-only", "--format=", "HEAD").split())


def _status(c: Components) -> str:
    return _git(c.layout.vault_root, "status", "--porcelain", "-uall")


# --- boot recovery -----------------------------------------------------------------


def test_a_dirty_tree_at_start_becomes_one_recovery_commit(tmp_path: Path) -> None:
    c = _components(tmp_path, "boot-dirty")
    vault = c.layout.vault_root
    (vault / "Notes").mkdir(exist_ok=True)
    (vault / "Notes" / "robin.md").write_text("---\ntitle: Robin Vale\n---\nLeft by a crash.\n", encoding="utf-8")
    (vault / ".a2kay" / "prompt.md").write_text("edited while down\n", encoding="utf-8")
    (vault / "scratch.bin").write_bytes(b"\0" * 32)
    before = _count(c)

    asyncio.run(recover_at_boot(c.write_scope, c.history))

    assert _count(c) == before + 1
    assert _subject(c) == "recovered: uncommitted changes found at startup"
    assert _files(c) == [".a2kay/prompt.md", "Notes/robin.md"]
    assert "A2kay-Principal: fs" in _git(vault, "show", "-s", "--format=%(trailers:only,unfold)", "HEAD")
    assert "scratch.bin" in _status(c)


def test_a_clean_tree_at_start_makes_no_commit(tmp_path: Path) -> None:
    c = _components(tmp_path, "boot-clean")
    before = _count(c)
    asyncio.run(recover_at_boot(c.write_scope, c.history))
    assert _count(c) == before


def test_serve_recovers_before_its_services_start(tmp_path: Path) -> None:
    from fastmcp import Client  # noqa: PLC0415

    from a2kay.serve import build_serve_server  # noqa: PLC0415

    c = _components(tmp_path, "boot-serve")
    (c.layout.vault_root / ".a2kay" / "prompt.md").write_text("edited while down\n", encoding="utf-8")
    server = build_serve_server(c, transport="http", enable_spoke=False)

    async def start() -> None:
        async with Client(server):
            pass

    asyncio.run(start())
    assert _subject(c) == "recovered: uncommitted changes found at startup"


# --- the watcher's batch -----------------------------------------------------------


#: The watcher's batch window in these tests, and how long a test that expects nothing waits:
#: five windows. Waiting out the 10 s poll ceiling instead made each such test 10 s long.
_DEBOUNCE_S = 0.2
_QUIET_S = 5 * _DEBOUNCE_S


def _watch(c: Components, until: Callable[[], bool] | None, *, act: Callable[[], Awaitable[object]]) -> None:
    """Run the watcher, `act`, then wait for `until()` — or, with `until=None`, for the quiet
    period in which a batch that was going to land would have."""

    async def scenario() -> None:
        service = make_fs_watcher_service(c, debounce_ms=int(_DEBOUNCE_S * 1000))
        task = asyncio.create_task(service(SimpleNamespace(internal_url=None, transport="http")))
        try:
            await asyncio.sleep(2 * _DEBOUNCE_S)
            await act()
            if until is None:
                await asyncio.sleep(_QUIET_S)
                return
            for _ in range(100):
                if until():
                    break
                await asyncio.sleep(0.1)
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    asyncio.run(scenario())


def test_an_edit_made_in_an_editor_is_committed_as_an_external_edit(tmp_path: Path) -> None:
    c = _components(tmp_path, "watch-edit")
    asyncio.run(c.entity_router.create(type_="note", id_="orient", title="Orient"))
    note = c.layout.vault_root / "Notes" / "orient.md"

    async def edit() -> None:
        note.write_text(note.read_text(encoding="utf-8") + "\nEdited in Obsidian.\n", encoding="utf-8")

    _watch(c, lambda: _subject(c) == "external edit", act=edit)

    assert _subject(c) == "external edit"
    assert _files(c) == ["Notes/orient.md"]
    assert "A2kay-Principal: fs" in _git(c.layout.vault_root, "show", "-s", "--format=%(trailers:only,unfold)", "HEAD")


def test_a_verb_write_is_not_recommitted_by_the_watcher(tmp_path: Path) -> None:
    c = _components(tmp_path, "watch-verb")

    async def create() -> None:
        await c.entity_router.create(type_="note", id_="acme", title="Acme")

    before = _count(c)
    _watch(c, None, act=create)

    assert _count(c) == before + 1
    assert _subject(c).startswith("entity.create")


def test_while_a_merge_conflict_locks_the_vault_the_watcher_stands_aside(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    c = _components(tmp_path, "watch-locked")
    vault = c.layout.vault_root
    asyncio.run(c.entity_router.create(type_="note", id_="robin", title="Robin Vale", body="Met at Acme.\n"))
    note = vault / "Notes" / "robin.md"
    who = ("-c", "user.name=S", "-c", "user.email=s@example.com")
    _git(vault, "checkout", "-q", "-b", "laptop")
    note.write_text(note.read_text(encoding="utf-8").replace("Acme.", "Acme, in Lisbon."), encoding="utf-8")
    _git(vault, *who, "commit", "-qam", "laptop")
    _git(vault, "checkout", "-q", "main")
    note.write_text(note.read_text(encoding="utf-8").replace("Acme.", "Acme, in Porto."), encoding="utf-8")
    _git(vault, *who, "commit", "-qam", "desk")
    subprocess.run(["git", "-C", str(vault), *who, "merge", "laptop"], capture_output=True, check=False)
    before = _count(c)

    async def edit() -> None:
        (vault / "Notes" / "fabrikam.md").write_text("---\ntype: note\ntitle: Fabrikam\n---\n", encoding="utf-8")

    _watch(c, None, act=edit)

    assert _count(c) == before
    assert c.graph.get_node("kay://entity/note/fabrikam") is None
    assert not [r for r in caplog.records if "could not apply" in r.getMessage()]  # it stood aside, nothing refused it


# --- the daily workspace sweep -----------------------------------------------------


def test_the_sweep_commits_small_files_and_reports_the_rest(tmp_path: Path) -> None:
    c = _components(tmp_path, "sweep")
    vault = c.layout.vault_root
    (vault / "Projects").mkdir(exist_ok=True)
    (vault / "Projects" / "notes.json").write_text("x" * 4096, encoding="utf-8")
    (vault / "Projects" / "recording.m4a").write_bytes(b"\1" * (20 * 1024 * 1024))
    (vault / ".env").write_text("SECRET=1\n", encoding="utf-8")
    (vault / "big-tracked.pdf").write_bytes(b"\2" * (2 * 1024 * 1024))
    _git(vault, "add", "big-tracked.pdf")
    _git(vault, "-c", "user.name=S", "-c", "user.email=s@example.com", "commit", "-qm", "pdf")
    (vault / "big-tracked.pdf").write_bytes(b"\3" * (2 * 1024 * 1024))

    report = asyncio.run(sweep_workspace(c.write_scope, c.history))

    assert _subject(c) == "workspace"
    assert _files(c) == ["Projects/notes.json", "big-tracked.pdf"]
    assert report.too_large == ("Projects/recording.m4a",)
    assert report.refused == (".env",)


def test_the_sweep_service_runs_on_first_start_and_then_waits_a_day(tmp_path: Path) -> None:
    c = _components(tmp_path, "sweep-service")
    (c.layout.vault_root / "todo.txt").write_text("call Sam Okoro\n", encoding="utf-8")
    now = [datetime(2026, 9, 29, 9, 0, tzinfo=UTC)]
    stamp = tmp_path / "sweep.stamp"

    service = make_workspace_sweep_service(c, stamp=stamp, clock=lambda: now[0], tick=0.01)

    async def run_until(done: Callable[[], bool], *, settle: float = 0.2) -> None:
        """Run the service until ``done()`` holds (or 15 s pass), then a little longer so a
        second, unwanted sweep would have had its chance."""
        task = asyncio.create_task(service(SimpleNamespace(internal_url=None, transport="http")))
        for _ in range(150):
            if done():
                break
            await asyncio.sleep(0.1)
        await asyncio.sleep(settle)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    asyncio.run(run_until(stamp.exists))
    assert _subject(c) == "workspace"
    swept = _count(c)

    (c.layout.vault_root / "later.txt").write_text("follow up with Fabrikam\n", encoding="utf-8")
    now[0] += timedelta(hours=2)
    asyncio.run(run_until(lambda: True, settle=0.3))
    assert _count(c) == swept

    now[0] += timedelta(hours=23)
    asyncio.run(run_until(lambda: _count(c) == swept + 1))
    assert _count(c) == swept + 1
