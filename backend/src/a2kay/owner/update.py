"""Bring a checkout's a2kay up to origin/main, restart its server and check the running build (``a2kay owner-update``).

Git, then the locked reinstall (``tools/owner_install/owner_install.py install``), work wherever git and uv do. The restart
is the macOS login item's (launchd): elsewhere the update ends after the install and asks for the restart.

The checks read the server's ``/healthz``: the build must be this checkout's, it must be ready (so the vault opened, in a
format this code reads) and its environment must match ``uv.lock``. Every effect on the machine is in :class:`Machine`.
"""

from __future__ import annotations

import http.client
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from launchd_agent import user_agents_dir
from pydantic import BaseModel

from a2kay.core.ports import DEFAULT_PORT
from a2kay.owner import login_item
from a2kay.transport.version import build_identity

if TYPE_CHECKING:
    from collections.abc import Callable

#: Seconds the restarted server has to report ready: a rebuild of the derived index takes several minutes.
DEFAULT_WAIT = 600.0
_POLL_S = 2.0
_HEALTH_TIMEOUT_S = 5.0
_BUILD = re.compile(r"\.g[0-9a-f]+")
_INSTALLER = Path("tools") / "owner_install" / "owner_install.py"


class UpdateError(RuntimeError):
    """The update stopped at a step; the message says which and why."""


class _Lock(BaseModel):
    state: str


class Health(BaseModel):
    """What the update reads of the server's ``/healthz``."""

    ready: bool
    version: str
    message: str = ""
    lock: _Lock | None = None


@dataclass(frozen=True)
class Machine:
    """Everything an update does to the machine it runs on."""

    run: Callable[[list[str], Path], subprocess.CompletedProcess[str]]  # output captured
    stream: Callable[[list[str], Path], int]  # output shown as it comes: the install takes minutes
    health: Callable[[int], Health | None]
    clock: Callable[[], float]
    sleep: Callable[[float], None]
    say: Callable[[str], None]
    platform: str
    agents_dir: Path


def run_captured(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False)


def _stream(cmd: list[str], cwd: Path) -> int:
    return subprocess.run(cmd, cwd=cwd, check=False).returncode


def read_health(port: int) -> Health | None:
    """The local server's ``/healthz``, ready (200) or not (503); None when nothing answers with one."""
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=_HEALTH_TIMEOUT_S)
    try:
        connection.request("GET", "/healthz")
        return Health.model_validate_json(connection.getresponse().read())
    except (OSError, ValueError, http.client.HTTPException):
        return None
    finally:
        connection.close()


def this_machine(say: Callable[[str], None]) -> Machine:
    return Machine(
        run=run_captured,
        stream=_stream,
        health=read_health,
        clock=time.monotonic,
        sleep=time.sleep,
        say=say,
        platform=sys.platform,
        agents_dir=user_agents_dir(Path.home()),
    )


def find_checkout(module_file: Path | None = None) -> Path:
    """The repository this code runs from (``<root>/backend/src/a2kay/owner/<file>``).

    An editable install and a checkout's venv both have one; a wheel or an image has none and is updated by replacing it.
    """
    here = module_file if module_file is not None else Path(__file__).resolve()
    root = here.parents[4]
    if not ((root / ".git").exists() and (root / _INSTALLER).is_file()):
        msg = f"this a2kay is not a checkout ({here.parent}): install a newer build instead"
        raise UpdateError(msg)
    return root


def update(checkout: Path, machine: Machine, *, instance: str = "default", port: int = DEFAULT_PORT, wait: float = DEFAULT_WAIT) -> None:
    """Fast-forward ``checkout`` to origin/main, reinstall, restart and verify; raise at the first step that fails.

    Nothing changes unless the checkout is a clean ``main`` with no commits of its own (and, on macOS, the login item is
    loaded: an update that cannot restart would leave the old server running).
    """
    launchd = machine.platform == "darwin"

    def launchctl(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return machine.run(cmd, checkout)

    if launchd:
        status = login_item.status(instance=instance, agents_dir=machine.agents_dir, run_launchctl=launchctl)
        if not (status.installed and status.loaded):
            msg = f"no login item {status.label} is loaded; install it: a2kay owner-login-item install --vault <vault>"
            raise UpdateError(msg)
    _fast_forward(checkout, machine)
    machine.say("reinstalling a2kay at the versions uv.lock pins")
    if machine.stream([sys.executable, str(checkout / _INSTALLER), "install"], checkout) != 0:
        msg = "the install failed (above); the running server was not restarted"
        raise UpdateError(msg)
    if not launchd:
        machine.say("installed. Only macOS has a login item to restart: restart your a2kay server yourself, then check `a2kay health`")
        return
    machine.say("restarting the server")
    login_item.restart(instance=instance, agents_dir=machine.agents_dir, run_launchctl=launchctl)
    _await_build(checkout, machine, port=port, wait=wait)


def _git(checkout: Path, machine: Machine, *args: str) -> str:
    done = machine.run(["git", *args], checkout)
    if done.returncode != 0:
        msg = f"git {' '.join(args)} failed: {done.stderr.strip()}"
        raise UpdateError(msg)
    return done.stdout.strip()


def _fast_forward(checkout: Path, machine: Machine) -> None:
    branch = _git(checkout, machine, "branch", "--show-current")
    if branch != "main":
        msg = f"on branch '{branch}', not main"
        raise UpdateError(msg)
    if dirty := _git(checkout, machine, "status", "--porcelain"):
        msg = f"uncommitted changes:\n{dirty}"
        raise UpdateError(msg)
    _ = _git(checkout, machine, "fetch", "--quiet", "origin", "main")
    ahead = _git(checkout, machine, "rev-list", "--count", "origin/main..HEAD")
    if ahead != "0":
        commits = _git(checkout, machine, "log", "--oneline", "origin/main..HEAD")
        msg = f"{ahead} local commit(s) not on origin/main:\n{commits}"
        raise UpdateError(msg)
    _ = _git(checkout, machine, "merge", "--quiet", "--ff-only", "origin/main")
    machine.say(f"at {_git(checkout, machine, 'log', '--oneline', '-1')}")


def _await_build(checkout: Path, machine: Machine, *, port: int, wait: float) -> None:
    """Wait for a ready server of the checkout's build; the old one may still answer first."""
    identity = build_identity(package=checkout / "backend" / "src" / "a2kay")
    expected = _BUILD.search(identity)
    if expected is None:
        msg = f"cannot tell this checkout's build from git ({identity})"
        raise UpdateError(msg)
    machine.say(f"waiting up to {wait:g}s for the server to run {identity}")
    deadline = machine.clock() + wait
    while True:
        health = machine.health(port)
        current = health is not None and expected.group() in _BUILD.findall(health.version)
        if health is not None and current and health.ready:
            break
        if machine.clock() >= deadline:
            raise UpdateError(_late(health, current=current, identity=identity, wait=wait))
        machine.sleep(_POLL_S)
    if health.lock is None or health.lock.state != "ok":
        msg = "the server's environment is not uv.lock's; `a2kay status` names the differences"
        raise UpdateError(msg)
    machine.say(f"updated: the server runs {health.version}")


def _late(health: Health | None, *, current: bool, identity: str, wait: float) -> str:
    if health is None:
        return f"no answer from the server's /healthz within {wait:g}s; see the login item's log"
    if not current:
        return f"the server reports another build ({health.version}) than this checkout's {identity}"
    return f"the server runs the new build but is not ready after {wait:g}s: {health.message}"


__all__ = ["DEFAULT_WAIT", "Health", "Machine", "UpdateError", "find_checkout", "read_health", "run_captured", "this_machine", "update"]
