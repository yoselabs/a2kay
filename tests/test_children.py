"""`any_proc.testing` (the shelf's child helper): a child a test starts does not outlive the test process."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import textwrap
import time
from pathlib import Path

_STAND_IN = textwrap.dedent(
    """
    import subprocess, sys
    from any_proc.testing import start_child
    # a child that itself starts a child, as `a2kay serve` does
    code = "import subprocess, sys; subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(300)']); import time; time.sleep(300)"
    child = start_child([sys.executable, "-c", code])
    print(child.pid, flush=True)
    sys.stdin.readline()
    """
)


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def _group_pids(pgid: int) -> list[int]:
    out = subprocess.run(["ps", "-A", "-o", "pid=,pgid="], capture_output=True, text=True, check=True).stdout
    return [int(p) for p, g in (line.split() for line in out.splitlines()) if int(g) == pgid]


def test_a_killed_test_process_leaves_no_child_or_grandchild() -> None:
    runner = subprocess.Popen(
        [sys.executable, "-c", _STAND_IN],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        cwd=Path.cwd(),
    )
    assert runner.stdout is not None
    child = int(runner.stdout.readline())
    # The grandchild starts: waited for, not slept on, so a loaded box only makes it slower (a2kay-lzv3).
    deadline = time.monotonic() + 30
    while len(_group_pids(child)) < 2 and time.monotonic() < deadline:
        time.sleep(0.05)
    assert len(_group_pids(child)) >= 2
    runner.send_signal(signal.SIGKILL)  # no finalizer runs
    runner.wait()
    runner.stdin.close()  # type: ignore[union-attr]
    runner.stdout.close()
    deadline = time.monotonic() + 3
    while _group_pids(child) and time.monotonic() < deadline:
        time.sleep(0.1)
    assert _group_pids(child) == []
