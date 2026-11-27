"""Child processes a test starts and must not leave behind.

A child lives in its own process group (so its own children die with it) and a detached
watcher kills that group when the test process vanishes (SIGKILL, a crashed xdist worker,
a closed terminal) and no finalizer ran. Orphaned `a2kay serve` processes outlived their
run for days before this (a2kay-71ou)."""

from __future__ import annotations

import atexit
import contextlib
import os
import signal
import subprocess
import sys
from typing import Any

_WATCHER = """
import os, signal, sys, time
owner, group = int(sys.argv[1]), int(sys.argv[2])
while os.getppid() == owner:
    try:
        os.killpg(group, 0)
    except ProcessLookupError:
        sys.exit(0)
    time.sleep(0.2)
for sig in (signal.SIGTERM, signal.SIGKILL):
    try:
        os.killpg(group, sig)
    except ProcessLookupError:
        sys.exit(0)
    time.sleep(2)
"""

type Child = subprocess.Popen[Any]

_live: list[Child] = []
# Each child's watcher, held so the Popen is not collected while it still runs (a collected live Popen is a ResourceWarning,
# an error under `filterwarnings = ["error"]`); `kill_group` reaps it once the group is gone and the watcher exits on its own.
_watchers: dict[int, subprocess.Popen[Any]] = {}


def kill_group(child: subprocess.Popen[Any], *, grace: float = 10.0) -> None:
    """Stop `child` and everything it started: SIGTERM to the group, SIGKILL after `grace`."""
    with contextlib.suppress(ProcessLookupError):
        os.killpg(child.pid, signal.SIGTERM)
    with contextlib.suppress(subprocess.TimeoutExpired):
        child.wait(grace)
    with contextlib.suppress(ProcessLookupError):
        os.killpg(child.pid, signal.SIGKILL)
    child.wait()
    for pipe in (child.stdin, child.stdout, child.stderr):
        if pipe is not None:
            pipe.close()
    if child in _live:
        _live.remove(child)
    watcher = _watchers.pop(child.pid, None)
    if watcher is not None:
        with contextlib.suppress(subprocess.TimeoutExpired):
            watcher.wait(5)


def spawn(argv: list[str], **kwargs: Any) -> subprocess.Popen[Any]:
    """`subprocess.Popen(argv, **kwargs)` as the leader of a new process group, watched."""
    child = subprocess.Popen(argv, start_new_session=True, **kwargs)
    _watchers[child.pid] = subprocess.Popen(
        [sys.executable, "-c", _WATCHER, str(os.getpid()), str(child.pid)],
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    _live.append(child)
    return child


@atexit.register
def _reap_all() -> None:
    for child in _live:
        kill_group(child, grace=2.0)
