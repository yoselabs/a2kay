"""History, the remote and the background tasks (STEPS.md).

`the vault's remote is ...` gives the vault a local bare remote and serves it with the
history-sync service, as `serve` runs it, on the scenario's clock. An owner's `a2kay sync`
runs on the server, on the same sync the service drives; the service's periodic work (push,
fetch) runs only when the scenario says `the background push runs ...`, one pass each time.
"""

from __future__ import annotations

import asyncio
import contextlib
import fcntl
import os
import shutil
import subprocess
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from unittest.mock import Mock

import git_porcelain.lfs as git_lfs
import pytest
from git_porcelain.testing import git
from pytest_bdd import given, parsers, then, when
from watchfiles import Change

from a2kay.app import init_vault
from a2kay.routers import admin
from a2kay.services.history import sync as history_sync
from a2kay.services.history.commits import commit_external_edits
from a2kay.services.history.sync import HistorySync, head_commit_time, history_sync_for, make_history_sync_service, read_status
from a2kay.services.history.watcher import _apply_entity_burst
from tests.usecases.steps.jobs import duration, wait_until

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable
    from pathlib import Path
    from types import SimpleNamespace

    from a2kay.core.vault.layout import VaultLayout
    from a2kay.core.writes.write_scope import WriteScope
    from a2kay.services.history.commits import History
    from tests.usecases.conftest import Agent


class _Gate:
    """The sync service's sleep between passes: a pass runs when the scenario lets one
    through (`the background push runs ...`)."""

    def __init__(self) -> None:
        self.allowed = 0
        self.passes = 0

    async def sleep(self, _seconds: float) -> None:
        self.passes += 1
        # A counter a step bumps from another thread: no event to await.
        while not self.allowed:  # noqa: ASYNC110
            await asyncio.sleep(0.02)
        self.allowed -= 1

    def __getattr__(self, name: str) -> object:
        return getattr(asyncio, name)


def _sync_service(agent: Agent) -> Callable[[SimpleNamespace], Awaitable[None]]:
    async def service(ctx: SimpleNamespace) -> None:
        # The server's one sync, which `a2kay sync` through the server acts on too.
        sync = agent.c.admin_router.history_sync
        agent.extra["sync"] = sync
        await make_history_sync_service(sync)(ctx)

    return service


def _on_the_scenario_clock(agent: Agent) -> None:
    """The server's sync runs on the scenario's clock."""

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
        # Every state but "removed" starts from a remote the vault has pushed to.
        git(agent.root, "init", "-q", "--bare", "-b", "main", str(remote))
        git(vault, "remote", "add", "origin", str(remote))
        git(vault, "push", "-q", "-u", "origin", "main")
        agent.extra["remote"] = remote
    if state == "shared with another machine":
        git(agent.root, "clone", "-q", str(remote), str(agent.root / "other"))
    elif state == "removed":
        git(vault, "remote", "remove", "origin")
    elif state == "unreachable":
        # This scenario owns alert timing, not network behavior: random ports and real connection
        # waits made it nondeterministic (a2kay-02xn; the classifier bug belongs to shelf-xxgk).
        for verb in ("push", "fetch"):
            agent.monkeypatch.setattr(
                history_sync.git, verb, Mock(side_effect=history_sync.git.RemoteError("Connection refused", reason="offline"))
            )
    # The server runs its history sync from now on, on the scenario's clock.
    gate = _Gate()
    agent.monkeypatch.setattr(history_sync, "asyncio", gate)
    agent.extra["gate"] = gate
    agent.stop()
    _on_the_scenario_clock(agent)
    agent.serve(services=(_sync_service(agent),))
    agent.session()
    agent.runner.run(wait_until(lambda: gate.passes > 0))


@given("A2KAY_VAULT_REMOTE names a remote another machine pushed a vault to")
def _vault_remote(agent: Agent) -> None:
    # The vault a deployment clones (ADR 0066): made and pushed by another machine, with one
    # project and one binary attachment, which goes to the remote's LFS store.
    from tests.usecases.conftest import INSTANCE  # noqa: PLC0415 — conftest imports this module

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
        # The periodic sync: it fetches and merges, and never finishes a merge on its own.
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
    """One debounced burst of the file watcher over what the owner wrote by hand: the
    watcher's own handler, then its commit of the outside edit."""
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
    # Sol's state: this machine stopped at an older format, another machine migrated and pushed.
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
    # Mac and Sol start together: this server has read the upstream at the old format, then the other
    # one migrates its clone and pushes, before this server pushes its own (identical) migration.
    from a2kay.__main__ import main as a2kay_main  # noqa: PLC0415
    from a2kay_migrations import auto  # noqa: PLC0415

    other, real = agent.root / "other", auto.upstream_format
    ident = ["-c", "user.name=Robin Vale", "-c", "user.email=robin@example.test"]

    def read_then_race(vault: Path) -> int | None:
        seen = real(vault)
        agent.monkeypatch.setattr(auto, "upstream_format", real)
        # Its own date: two migrations made in the same second are one commit, and this server's push would find nothing to race.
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
    # Two branches write the same file differently; the merge stops on it and git's MERGE_HEAD is the conflict lock.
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


@given("another a2kay holds the vault")
def _another_holds_the_vault(agent: Agent) -> None:
    # A second descriptor on the owner lock, as a second process's: the first holder is this one.
    from a2kay.core.vault.layout import VaultLayout  # noqa: PLC0415
    from tests.usecases.conftest import INSTANCE  # noqa: PLC0415 — conftest imports this module

    lock = VaultLayout.resolve(INSTANCE, agent.vault, None).owner_lock
    lock.parent.mkdir(parents=True, exist_ok=True)
    held = os.open(lock, os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(held, fcntl.LOCK_EX)
    agent.cleanups.append(lambda: os.close(held))


@given("the vault has a commit its upstream lacks")
def _vault_has_its_own_commit(agent: Agent) -> None:
    (agent.vault / "scratch.md").write_text("local only\n", encoding="utf-8")
    git(agent.vault, "add", "-A")
    git(agent.vault, "-c", "user.name=Robin Vale", "-c", "user.email=robin@example.test", "commit", "-qm", "a local commit")


@given("the vault's upstream is unreachable")
def _upstream_unreachable(agent: Agent) -> None:
    git(agent.vault, "remote", "set-url", "origin", str(agent.root / "gone.git"))
