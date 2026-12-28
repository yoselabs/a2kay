from __future__ import annotations

import os
import threading
from typing import TYPE_CHECKING

from a2kay.jobsdk import main as job_main
from a2kay.jobsdk.parent_watch import die_with_parent

if TYPE_CHECKING:
    import pytest


def test_a_child_whose_parent_changed_exits_and_one_whose_parent_is_there_does_not() -> None:
    seen: list[int] = []
    looks = iter([4242, 4242, 4242, 1])
    exits: list[int] = []
    gone = threading.Event()

    def getppid() -> int:
        seen.append(next(looks))
        return seen[-1]

    def leave(code: int) -> None:
        exits.append(code)
        gone.set()

    watcher = die_with_parent(4242, poll=0.001, getppid=getppid, leave=leave)
    assert gone.wait(5)
    watcher.join(5)
    assert exits == [75]
    assert seen == [4242, 4242, 4242, 1]


def test_a_looped_back_job_watches_its_server_and_a_standalone_one_does_not(monkeypatch: pytest.MonkeyPatch) -> None:
    watched: list[int] = []
    monkeypatch.setattr(job_main, "die_with_parent", watched.append)
    monkeypatch.setattr(job_main, "run_job_file", lambda *_a, **_k: {"status": "success"})
    monkeypatch.setattr(job_main, "emit", lambda _payload: None)
    for name in (job_main.SPOKE_URL_ENV, job_main.SPOKE_TOKEN_ENV):
        monkeypatch.delenv(name, raising=False)
    assert job_main.main(["job.py"]) == 0
    assert watched == []
    monkeypatch.setenv(job_main.SPOKE_URL_ENV, "http://127.0.0.1:1/mcp/")
    monkeypatch.setenv(job_main.SPOKE_TOKEN_ENV, "token")
    assert job_main.main(["job.py"]) == 0
    assert watched == [os.getppid()]
