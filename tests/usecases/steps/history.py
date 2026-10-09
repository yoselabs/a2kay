"""History, the remote and the background tasks (STEPS.md).

`the vault's remote is ...` gives the vault a local bare remote and serves it with the
history-sync service, as `serve` runs it, on the scenario's clock. The service answers an
owner's `a2kay sync` as soon as it is asked; its periodic work (push, fetch) runs only when
the scenario says `the background push runs ...`, one pass each time.
"""

from __future__ import annotations

import asyncio
import subprocess
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from pytest_bdd import given, parsers, then, when
from watchfiles import Change

from a2kay.services import history_sync
from a2kay.services.history import commit_external_edits
from a2kay.services.history_sync import head_commit_time, history_sync_for, make_history_sync_service, read_status
from a2kay.services.watcher import _apply_entity_burst
from tests.usecases.steps.jobs import duration, wait_until

if TYPE_CHECKING:
    from pathlib import Path

    from tests.usecases.conftest import Agent


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)
    assert done.returncode == 0, f"git {' '.join(args)}: {done.stderr}"
    return done.stdout


class _Gate:
    """The sync service's sleep between passes: a pass runs when an owner asked for a sync,
    or when the scenario lets one through (`the background push runs ...`)."""

    def __init__(self, request: Path) -> None:
        self.request = request
        self.allowed = 0
        self.passes = 0

    async def sleep(self, _seconds: float) -> None:
        self.passes += 1
        # What it waits on includes a file another process writes: no event to await.
        while not (self.allowed or self.request.exists()):  # noqa: ASYNC110
            await asyncio.sleep(0.02)
        if self.allowed and not self.request.exists():
            self.allowed -= 1

    def __getattr__(self, name: str) -> Any:
        return getattr(asyncio, name)


def _sync_service(agent: Agent, gate: _Gate) -> Any:
    async def service(ctx: Any) -> None:
        c = agent.c
        sync = history_sync_for(c.layout, scope=c.write_scope, history=c.history, reindex=c.admin_router.reconcile, clock=agent.clock.now)
        agent.extra["sync"] = sync
        await make_history_sync_service(sync, request_path=c.layout.sync_request_path)(ctx)

    return service


@given(parsers.re(r"the vault's remote is (?P<state>shared with another machine|removed|turned off|unreachable)"))
def _remote(agent: Agent, state: str) -> None:
    vault, remote = agent.vault, agent.root / "remote.git"
    if state == "turned off":
        agent.monkeypatch.setenv("A2KAY_HISTORY_REMOTE", "off")
    if not remote.exists():
        # Every state but "removed" starts from a remote the vault has pushed to.
        _git(agent.root, "init", "-q", "--bare", "-b", "main", str(remote))
        _git(vault, "remote", "add", "origin", str(remote))
        _git(vault, "push", "-q", "-u", "origin", "main")
        agent.extra["remote"] = remote
    if state == "shared with another machine":
        _git(agent.root, "clone", "-q", str(remote), str(agent.root / "other"))
    elif state == "removed":
        _git(vault, "remote", "remove", "origin")
    elif state == "unreachable":
        # The upstream stays configured; the address answers nothing.
        _git(vault, "remote", "set-url", "origin", f"http://127.0.0.1:{agent.port}/remote.git")
    # The server runs its history sync from now on, on the scenario's clock.
    gate = _Gate(agent.c.layout.sync_request_path)
    agent.monkeypatch.setattr(history_sync, "asyncio", gate)
    agent.extra["gate"] = gate
    agent.stop()
    agent.serve(services=(_sync_service(agent, gate),))
    agent.session()
    agent.runner.run(wait_until(lambda: gate.passes > 0))


@given(parsers.re(r'another machine puts the file "(?P<path>[^"]+)" in the vault containing:'))
@when(parsers.re(r'another machine puts the file "(?P<path>[^"]+)" in the vault containing:'))
def _other_machine_puts(agent: Agent, path: str, docstring: str) -> None:
    other = agent.root / "other"
    target = other / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(docstring + "\n", encoding="utf-8")
    _git(other, "add", "-A")
    _git(other, "commit", "-qm", f"edit {path} on another machine")
    _git(other, "push", "-q", "origin", "main")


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
    local = _git(agent.vault, "rev-parse", "HEAD").strip()
    theirs = subprocess.run(["git", "-C", str(remote), "rev-parse", "main"], capture_output=True, text=True, check=False).stdout.strip()
    assert (theirs == local) == (has == "has"), f"remote main {theirs}, local HEAD {local}"


@then(parsers.re(r"the last (?P<n>\d+) commits name different sessions"))
def _sessions(agent: Agent, n: str) -> None:
    out = _git(agent.vault, "log", f"-{n}", "--format=%(trailers:key=A2kay-Session,valueonly)%x00")
    sessions = [s.strip() for s in out.split("\0")][: int(n)]
    assert all(sessions), f"a commit names no session: {sessions}"
    assert len(set(sessions)) == len(sessions), f"the sessions repeat: {sessions}"
