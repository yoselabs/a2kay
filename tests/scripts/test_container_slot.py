"""`scripts/container_slot.py`: a heavy container job runs only in a free machine-wide slot.

The script runs under the host's python3, so it is driven here as a subprocess, against a slot
directory under `tmp_path`.
"""

from __future__ import annotations

import fcntl
import os
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).parents[2] / "scripts" / "container_slot.py"


def _slot(slots: Path, argv: list[str]) -> subprocess.Popen[str]:
    return subprocess.Popen(
        [sys.executable, str(SCRIPT), "--slots", "1", "--dir", str(slots), "--", *argv],
        stderr=subprocess.PIPE,
        text=True,
    )


def test_a_free_slot_runs_the_command_and_returns_its_code(tmp_path: Path) -> None:
    proc = _slot(tmp_path, [sys.executable, "-c", "raise SystemExit(3)"])
    _, err = proc.communicate(timeout=10)
    assert proc.returncode == 3
    assert "waiting" not in err


def test_every_slot_taken_holds_the_command_back_and_names_the_holder(tmp_path: Path) -> None:
    held = os.open(tmp_path / "slot-0.lock", os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
    os.write(held, b"pid 1: just _check-container\n")
    ran = tmp_path / "ran"
    proc = _slot(tmp_path, [sys.executable, "-c", f"open({str(ran)!r}, 'w').close()"])
    try:
        assert proc.stderr is not None
        line = proc.stderr.readline()
        assert "waiting for a container slot: all 1 in use" in line
        assert "just _check-container" in line
        assert proc.poll() is None
        assert not ran.exists()
    finally:
        proc.kill()
        proc.communicate(timeout=10)
        os.close(held)


def test_help_explains_the_queue_and_runs_nothing(tmp_path: Path) -> None:
    run = subprocess.run([sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True, check=False, timeout=10, cwd=tmp_path)
    assert run.returncode == 0
    assert "--slots" in run.stdout
