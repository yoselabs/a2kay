from __future__ import annotations

import asyncio
import contextlib
import fcntl
import os
import shlex
import shutil
import subprocess
import tempfile
import threading
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from unittest.mock import Mock

import git_porcelain as git_api
import git_porcelain.lfs as git_lfs
import pytest
from git_porcelain.testing import git
from process_lock import ProcessLock
from pytest_bdd import given, parsers, then, when
from watchfiles import Change

from a2kay.app import init_vault
from a2kay.routers import admin
from a2kay.services.history import sync as history_sync
from a2kay.services.history.commits import commit_external_edits
from a2kay.services.history.sync import HistorySync, history_sync_for, make_history_sync_service, read_status
from a2kay.services.history.sync.notices import Notice
from a2kay.services.history.sync.support import head_commit_time
from a2kay.services.history.watcher import _apply_entity_burst
from tests._helpers import dig
from tests.usecases.steps.jobs import duration, wait_until

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping
    from pathlib import Path
    from types import SimpleNamespace

    from git_porcelain.real import Done
    from process_lock import Waiting

    from a2kay.core.vault.layout import VaultLayout
    from a2kay.core.writes.write_scope import WriteScope
    from a2kay.services.history.commits import History
    from tests.usecases.conftest import Agent


class _Gate:
    def __init__(self) -> None:
        self.allowed = 0
        self.passes = 0

    async def sleep(self, _seconds: float) -> None:
        self.passes += 1
        while not self.allowed:  # noqa: ASYNC110
            await asyncio.sleep(0.02)
        self.allowed -= 1

    def __getattr__(self, name: str) -> object:
        return getattr(asyncio, name)


@given("the record merge git command times out once")
def _record_merge_timeout(agent: Agent) -> None:
    real = git_api.RealRepo.try_run
    failed = False

    def invoke(
        _self: git_api.RealRepo,
        cwd: Path,
        *args: str,
        pin: bool = True,
        stdin: str | None = None,
        env: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> Done:
        nonlocal failed
        if "merge-tree" in args and not failed:
            assert timeout is not None
            assert 0 < timeout <= 60
            failed = True
            msg = "git merge-tree timed out after 60s"
            raise git_api.GitTimeout(msg)
        return real(_self, cwd, *args, pin=pin, stdin=stdin, env=env, timeout=timeout)

    agent.monkeypatch.setattr(git_api.RealRepo, "try_run", invoke)


def _start_and_wait_for_the_first_sync(agent: Agent) -> None:
    gate = agent.extra.get("gate")
    parked = gate.passes if isinstance(gate, _Gate) else 0
    agent.session()
    if isinstance(gate, _Gate):
        agent.runner.run(wait_until(lambda: gate.passes > parked))


@given(parsers.parse('sync uses symlinked "{place}" paths'))
def _symlinked_sync_paths(agent: Agent, place: str) -> None:
    if place in {"temporary", "temporary and vault"}:
        real = agent.root / "real-temp"
        real.mkdir()
        link = agent.root / "linked-temp"
        link.symlink_to(real, target_is_directory=True)
        agent.monkeypatch.setenv("TMPDIR", str(link))
        agent.monkeypatch.setattr(tempfile, "tempdir", str(link))
    if place in {"vault", "temporary and vault"}:
        agent.stop()
        real = agent.root / "real-vault"
        agent.vault.rename(real)
        agent.vault.symlink_to(real, target_is_directory=True)
        _start_and_wait_for_the_first_sync(agent)


@given(parsers.parse("the vault has {count:d} extra loose git objects"))
def _loose_objects(agent: Agent, count: int) -> None:
    source = agent.root / "loose-inputs"
    source.mkdir()
    files = [source / str(i) for i in range(count)]
    for i, path in enumerate(files):
        path.write_text(f"unreachable survey object {i}\n", encoding="utf-8")
    objects = git_api.run_git(
        agent.vault, "hash-object", "-w", "--stdin-paths", stdin="".join(f"{p}\n" for p in files), ambient=os.environ
    ).splitlines()
    agent.extra["loose_objects"] = objects


@then("the vault has packed its loose objects and every original object is readable")
def _packed_objects(agent: Agent) -> None:
    assert "loose_objects" in agent.extra
    stats = dict(line.split(": ", 1) for line in git(agent.vault, "count-objects", "-v").splitlines())
    assert int(stats["in-pack"]) > 0
    assert int(stats["count"]) <= 1000
    objects = agent.extra["loose_objects"]
    readable = git_api.run_git(agent.vault, "cat-file", "--batch", stdin="\n".join(objects) + "\n", ambient=os.environ)
    expected: list[str] = []
    for i, oid in enumerate(objects):
        body = f"unreachable survey object {i}\n"
        expected.append(f"{oid} blob {len(body)}\n{body}\n")
    assert readable == "".join(expected)
    assert not (agent.vault / ".git/objects/maintenance.lock").exists()


@given(parsers.parse('another machine runs git "{arguments}"'))
@when(parsers.parse('another machine runs git "{arguments}"'))
def _other_machine_git(agent: Agent, arguments: str) -> None:
    git(agent.root / "other", *shlex.split(arguments))


@then(parsers.parse('the sync ask holds the dropped text "{text}"'))
def _ask_holds_dropped_text(agent: Agent, text: str) -> None:
    notice = Notice.model_validate(dig(agent.last, "fields", "payload"))
    assert notice.content is not None
    assert text in notice.content.decode("utf-8")


def _sync_service(agent: Agent) -> Callable[[SimpleNamespace], Awaitable[None]]:
    async def service(ctx: SimpleNamespace) -> None:
        sync = agent.c.admin_router.history_sync
        agent.extra["sync"] = sync
        await make_history_sync_service(sync)(ctx)

    return service


def _on_the_scenario_clock(agent: Agent) -> None:

    def build(
        layout: VaultLayout,
        *,
        scope: WriteScope,
        history: History,
        reindex: Callable[[], Awaitable[object]] | None = None,
        after_merge: Callable[[], Awaitable[object]] | None = None,
    ) -> HistorySync:
        return history_sync_for(layout, scope=scope, history=history, reindex=reindex, after_merge=after_merge, clock=agent.clock.now)

    agent.monkeypatch.setattr(admin, "history_sync_for", build)


@given(parsers.re(r"the vault's remote is (?P<state>shared with another machine|removed|turned off|unreachable)"))
def _remote(agent: Agent, state: str) -> None:
    vault, remote = agent.vault, agent.root / "remote.git"
    if state == "turned off":
        agent.monkeypatch.setenv("A2KAY_HISTORY_REMOTE", "off")
    if not remote.exists():
        git(agent.root, "init", "-q", "--bare", "-b", "main", str(remote))
        git(vault, "remote", "add", "origin", str(remote))
        git(vault, "push", "-q", "-u", "origin", "main")
        agent.extra["remote"] = remote
    if state == "shared with another machine":
        git(agent.root, "clone", "-q", str(remote), str(agent.root / "other"))
    elif state == "removed":
        git(vault, "remote", "remove", "origin")
    elif state == "unreachable":
        for verb in ("push", "fetch"):
            agent.monkeypatch.setattr(
                history_sync.git, verb, Mock(side_effect=history_sync.git.RemoteError("Connection refused", reason="offline"))
            )
    gate = _Gate()
    agent.monkeypatch.setattr(history_sync, "asyncio", gate)
    agent.extra["gate"] = gate
    agent.stop()
    _on_the_scenario_clock(agent)
    agent.serve(services=(_sync_service(agent),))
    agent.session()
    agent.runner.run(wait_until(lambda: gate.passes > 0))


@given(parsers.parse("the startup history fetch takes {seconds:d} seconds"), target_fixture="startup_fetch")
def _busy_startup_fetch(agent: Agent, seconds: int) -> tuple[threading.Event, _Gate]:
    agent.stop()
    started, release = threading.Event(), threading.Event()
    fetch = history_sync.git.fetch

    def busy_fetch(
        repo: Path, remote: str | None = None, *, ambient: Mapping[str, str], timeout: float = 120, config: Mapping[str, str] | None = None
    ) -> git_api.CommandResult:
        started.set()
        assert release.wait(5)
        if timeout < seconds:
            msg = "fetch timed out"
            raise git_api.RemoteError(msg, reason="offline")
        return fetch(repo, remote, ambient=ambient, timeout=timeout, config=config)

    agent.monkeypatch.setattr(history_sync.git, "fetch", busy_fetch)
    gate = _Gate()
    agent.monkeypatch.setattr(history_sync, "asyncio", gate)
    agent.extra["gate"] = gate
    agent.cleanups.append(release.set)
    agent.serve(services=(_sync_service(agent),))
    agent.session()
    agent.runner.run(wait_until(started.is_set))
    assert not release.is_set()
    assert gate.passes == 0
    return release, gate


@when("the startup history fetch finishes")
def _startup_fetch_finishes(agent: Agent, startup_fetch: tuple[threading.Event, _Gate]) -> None:
    release, gate = startup_fetch
    release.set()
    agent.runner.run(wait_until(lambda: gate.passes > 0))


@given("A2KAY_VAULT_REMOTE names a remote another machine pushed a vault to")
def _vault_remote(agent: Agent) -> None:
    from tests.usecases.conftest import INSTANCE  # noqa: PLC0415

    other, remote = agent.root / "first-machine", agent.root / "remote.git"
    other.mkdir()
    git(other, "init", "-q", "-b", "main")
    _ = init_vault(INSTANCE, vault_root=other, config_root=agent.root / "first-machine-config")
    project = other / "Projects" / "8"
    (project / "attachments").mkdir(parents=True)
    (project / "README.md").write_text('---\ntitle: Dock repair\ntype: project\nid: "8"\n---\nFix the pier.\n', encoding="utf-8")
    (project / "attachments" / "pier.bin").write_bytes(b"pier survey bytes\n")
    assert git_lfs.lfs_setup(other, ambient=os.environ), "git-lfs is not installed"
    git(other, "add", "-A")
    git(other, "commit", "-qm", "the vault on the first machine")
    git(agent.root, "init", "-q", "--bare", "-b", "main", str(remote))
    git(other, "remote", "add", "origin", str(remote))
    git_lfs.lfs_push(other, "origin", "main", ambient=os.environ)
    git(other, "push", "-q", "origin", "main")
    agent.extra["remote"] = remote
    agent.monkeypatch.setenv("A2KAY_VAULT_REMOTE", str(remote))


@given(parsers.re(r'another machine puts the file "(?P<path>[^"]+)" in the vault containing:'))
@when(parsers.re(r'another machine puts the file "(?P<path>[^"]+)" in the vault containing:'))
def _other_machine_puts(agent: Agent, path: str, docstring: str) -> None:
    other = agent.root / "other"
    target = other / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(docstring + "\n", encoding="utf-8")
    git(other, "add", "-A")
    git(other, "commit", "-qm", f"edit {path} on another machine")
    git(other, "push", "-q", "origin", "main")


def _one_pass(agent: Agent) -> None:
    gate = agent.extra.get("gate")
    assert isinstance(gate, _Gate), "the vault has no remote set up"
    before = gate.passes
    gate.allowed += 1
    agent.runner.run(wait_until(lambda: gate.passes > before))


@when(
    parsers.re(
        r"the background (?P<task>push|sync|file watcher) runs "
        r"(?P<when>once|(?P<after>\d+) seconds after the last commit|after failing for (?P<hours>\d+) hours)"
    )
)
def _background(agent: Agent, task: str, when: str, after: str | None, hours: str | None) -> None:
    if task == "file watcher":
        _watcher_burst(agent)
    elif task == "sync":
        agent.runner.run(agent.extra["sync"].sync(finish=False))
    elif after is not None:
        committed = head_commit_time(agent.vault)
        assert committed is not None
        agent.clock.offset = committed + duration(f"{after}s") - datetime.now(UTC)
        _one_pass(agent)
    elif hours is not None:
        status = read_status(agent.c.layout.history_status_path)
        assert status.unpushed_since, f"the push has not failed yet: {status}"
        since = datetime.fromisoformat(status.unpushed_since)
        agent.clock.offset = since + duration(f"{hours}h") - datetime.now(UTC)
        _one_pass(agent)
    else:
        _one_pass(agent)


def _watcher_burst(agent: Agent) -> None:
    c = agent.c
    paths = agent.extra.pop("hand edits", [])
    changes = {(Change.modified, str(agent.vault / p)) for p in paths}

    async def burst() -> None:
        await _apply_entity_burst(c, changes)
        await commit_external_edits(c.write_scope, c.history)

    agent.runner.run(burst())


@then(parsers.re(r"the remote (?P<has>has|lacks) the latest local commit"))
def _remote_has(agent: Agent, has: str) -> None:
    remote = agent.extra["remote"]
    local = git(agent.vault, "rev-parse", "HEAD").strip()
    theirs = subprocess.run(["git", "-C", str(remote), "rev-parse", "main"], capture_output=True, text=True, check=False).stdout.strip()
    assert (theirs == local) == (has == "has"), f"remote main {theirs}, local HEAD {local}"


@then(parsers.re(r"the last (?P<n>\d+) commits name different sessions"))
def _sessions(agent: Agent, n: str) -> None:
    out = git(agent.vault, "log", f"-{n}", "--format=%(trailers:key=A2kay-Session,valueonly)%x00")
    sessions = [s.strip() for s in out.split("\0")][: int(n)]
    assert all(sessions), f"a commit names no session: {sessions}"
    assert len(set(sessions)) == len(sessions), f"the sessions repeat: {sessions}"


def _commit_format(vault: Path, value: int, message: str) -> None:
    (vault / ".a2kay" / "vault-format.yml").write_text(f"format: {value}\n", encoding="utf-8")
    git(vault, "add", "-A")
    git(vault, "-c", "user.name=Robin Vale", "-c", "user.email=robin@example.test", "commit", "-qm", message)


@given(parsers.re(r"the vault is at format (?P<mine>\d+) and its upstream is at format (?P<theirs>\d+)"))
def _vault_behind_its_upstream(agent: Agent, mine: str, theirs: str) -> None:
    vault, remote, other = agent.vault, agent.root / "remote.git", agent.root / "other"
    _commit_format(vault, int(mine), f"the vault at format {mine}")
    git(agent.root, "init", "-q", "--bare", "-b", "main", str(remote))
    git(vault, "remote", "add", "origin", str(remote))
    git(vault, "push", "-q", "-u", "origin", "main")
    git(agent.root, "clone", "-q", str(remote), str(other))
    if theirs != mine:
        _commit_format(other, int(theirs), f"the vault at format {theirs}")
        git(other, "push", "-q", "origin", "main")
    agent.extra["remote"] = remote


@given("another server migrates and pushes the upstream just after this server reads it")
def _another_server_races(agent: Agent) -> None:
    from a2kay.__main__ import main as a2kay_main  # noqa: PLC0415
    from a2kay_migrations import auto  # noqa: PLC0415

    other, real = agent.root / "other", auto.upstream_format
    ident = ["-c", "user.name=Robin Vale", "-c", "user.email=robin@example.test"]

    def read_then_race(vault: Path) -> int | None:
        seen = real(vault)
        agent.monkeypatch.setattr(auto, "upstream_format", real)
        with pytest.MonkeyPatch.context() as env, contextlib.suppress(SystemExit):
            for var in ("GIT_AUTHOR_DATE", "GIT_COMMITTER_DATE"):
                env.setenv(var, "2026-01-01T00:00:00Z")
            a2kay_main(["migrate", "--vault", str(other)])
        git(other, *ident, "push", "-q", "origin", "main")
        return seen

    agent.monkeypatch.setattr(auto, "upstream_format", read_then_race)


@given(parsers.re(r"the vault is at format (?P<mine>\d+) under git, with no upstream"))
def _vault_without_upstream(agent: Agent, mine: str) -> None:
    _commit_format(agent.vault, int(mine), f"the vault at format {mine}")


@given(parsers.re(r'the vault is in a merge conflict on "(?P<path>[^"]+)"'))
def _vault_in_conflict(agent: Agent, path: str) -> None:
    vault = agent.vault
    ident = ["-c", "user.name=Robin Vale", "-c", "user.email=robin@example.test"]
    target = vault / path
    target.parent.mkdir(parents=True, exist_ok=True)
    git(vault, "checkout", "-q", "-b", "dock")
    target.write_text("May\n", encoding="utf-8")
    git(vault, "add", "-A")
    git(vault, *ident, "commit", "-qm", "may")
    git(vault, "checkout", "-q", "main")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("June\n", encoding="utf-8")
    git(vault, "add", "-A")
    git(vault, *ident, "commit", "-qm", "june")
    subprocess.run(["git", "-C", str(vault), *ident, "merge", "-q", "dock"], capture_output=True, check=False)


@given("the vault is not under git")
def _vault_without_git(agent: Agent) -> None:
    shutil.rmtree(agent.vault / ".git")


@given(parsers.re(r"another a2kay holds the vault(?: and (?P<state>keeps serving|releases it during restart))?$"))
def _another_holds_the_vault(agent: Agent, state: str | None) -> None:
    from a2kay.core.vault.layout import VaultLayout  # noqa: PLC0415
    from tests.usecases.conftest import INSTANCE  # noqa: PLC0415

    lock = VaultLayout.resolve(INSTANCE, agent.vault, None).owner_lock
    lock.parent.mkdir(parents=True, exist_ok=True)
    held = os.open(lock, os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(held, fcntl.LOCK_EX)
    agent.cleanups.append(lambda: os.close(held))
    if state is None:
        return
    acquire = ProcessLock.acquire

    def waiting(_waiting: Waiting) -> None:
        if state == "releases it during restart":
            fcntl.flock(held, fcntl.LOCK_UN)

    def take(cls: type[ProcessLock], path: Path, *, timeout: float = 0.0) -> ProcessLock:
        if timeout > 0:
            assert timeout == 10
            return acquire(path, timeout=0.1, on_wait=waiting)
        return acquire(path, timeout=timeout)

    agent.monkeypatch.setattr(ProcessLock, "acquire", classmethod(take))


@given("the vault has a commit its upstream lacks")
def _vault_has_its_own_commit(agent: Agent) -> None:
    (agent.vault / "scratch.md").write_text("local only\n", encoding="utf-8")
    git(agent.vault, "add", "-A")
    git(agent.vault, "-c", "user.name=Robin Vale", "-c", "user.email=robin@example.test", "commit", "-qm", "a local commit")


@given("the vault's upstream is unreachable")
def _upstream_unreachable(agent: Agent) -> None:
    git(agent.vault, "remote", "set-url", "origin", str(agent.root / "gone.git"))
