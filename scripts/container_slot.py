# ruff: noqa: INP001, T201 — a host-side just helper: its waiting notice goes to stderr
"""Run a command in one of N machine-wide slots, waiting while every slot is taken.

The heavy container jobs (`just check-container`, `test-container`, `prune`) each take a
whole Linux VM's worth of CPU; more than a couple at once and every one of them slows to a
crawl, and timing-sensitive tests fail. Each slot is an exclusive `flock` on
`~/.cache/a2kay/container-slots/slot-<i>.lock`: the kernel releases it when the holder dies,
so a killed job never leaves a slot taken. The descriptor is not inherited by the command.

    python3 scripts/container_slot.py --slots 2 -- just _check-container

Standard library only: it runs under the host's own python3, before any venv exists.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import os
import subprocess
import sys
import time
from pathlib import Path

SLOT_DIR = Path.home() / ".cache" / "a2kay" / "container-slots"
POLL_SECONDS = 2.0


def _take(path: Path, label: str) -> int | None:
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        return None
    os.ftruncate(fd, 0)
    os.write(fd, f"pid {os.getpid()}: {label}\n".encode())
    return fd


def _holders(paths: list[Path]) -> list[str]:
    found: list[str] = []
    for path in paths:
        with contextlib.suppress(OSError):
            text = path.read_text(encoding="utf-8").strip()
            if text:
                found.append(text)
    return found


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--slots", type=int, default=int(os.environ.get("CONTAINER_SLOTS") or 2))
    parser.add_argument("--dir", type=Path, default=SLOT_DIR)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("no command to run")
    slots = max(1, args.slots)
    args.dir.mkdir(parents=True, exist_ok=True)
    paths = [args.dir / f"slot-{i}.lock" for i in range(slots)]
    label = " ".join(command)
    waited = False
    while True:
        for path in paths:
            fd = _take(path, label)
            if fd is None:
                continue
            if waited:
                print(f"container slot free: running {label}", file=sys.stderr, flush=True)
            try:
                return subprocess.call(command)
            except KeyboardInterrupt:
                return 130
            finally:
                os.close(fd)  # closing the descriptor drops the flock
        if not waited:
            busy = "; ".join(_holders(paths)) or "holders unknown"
            print(
                f"waiting for a container slot: all {slots} in use ({busy}). CONTAINER_SLOTS=N raises the limit.",
                file=sys.stderr,
                flush=True,
            )
            waited = True
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
