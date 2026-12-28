"""The `owner/` use cases, collected from their feature files (see README.md)."""

from __future__ import annotations

import contextlib
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest
from git_porcelain.testing import git
from pytest_bdd import scenarios

from a2kay.services.history.sync.support import remote_lock
from a2kay.services.history.write_lock import git_write_lock
from tests.usecases.steps import owner

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

    from tests.usecases.conftest import Agent

scenarios("owner")


@pytest.mark.parametrize("command, code", [("merge --no-ff --no-edit side", 0), ("rev-parse -q --verify MERGE_HEAD", 1)])
@pytest.mark.parametrize("lock_name", ["remote_lock", "git_write_lock"])
def test_owner_git_waits_for_the_servers_git_operation(
    agent: Agent, monkeypatch: pytest.MonkeyPatch, command: str, code: int, lock_name: str
) -> None:
    agent.fresh()
    head = git(agent.vault, "rev-parse", "HEAD").strip()
    side = git(agent.vault, "commit-tree", "HEAD^{tree}", "-p", head, "-m", "another machine").strip()
    git(agent.vault, "update-ref", "refs/heads/side", side)
    attempted, ran = threading.Event(), threading.Event()
    real_run = subprocess.run
    argv = ["git", "-C", str(agent.vault), *command.split()]
    held_lock = remote_lock if lock_name == "remote_lock" else git_write_lock

    @contextlib.contextmanager
    def observed_lock(vault: Path) -> Generator[None]:
        attempted.set()
        with held_lock(vault):
            yield

    def observed_run(args: list[str], *, capture_output: bool, text: bool, check: bool) -> subprocess.CompletedProcess[str]:
        result = real_run(args, capture_output=capture_output, text=text, check=check)
        if args == argv:
            ran.set()
            attempted.set()
        return result

    monkeypatch.setattr(owner, lock_name, observed_lock, raising=False)
    monkeypatch.setattr(owner, "subprocess", SimpleNamespace(run=observed_run))
    with ThreadPoolExecutor(max_workers=1) as worker:
        with held_lock(agent.vault):
            transient = agent.vault / ".git" / ("index.lock" if command.startswith("merge") else "MERGE_HEAD")
            transient.write_text(head + "\n", encoding="utf-8")
            finished = worker.submit(owner.run_owner, agent, f"git {command}")
            try:
                assert attempted.wait(5), "the owner did not reach git"
                assert not ran.is_set(), f"owner git bypassed the server's locks: {agent.output}"
            finally:
                transient.unlink()
        finished.result(timeout=5)
    assert agent.output is not None
    assert agent.output[2] == code, agent.output
