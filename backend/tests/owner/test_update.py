"""a2kay.owner.update: bring a checkout's install up to origin/main, restart the server, check the running build.

Git is real (a throwaway origin and its clone). Everything else that would reach the machine (the install, launchctl,
the server, the clock) is a fake: nothing here installs, restarts or waits.
"""

from __future__ import annotations

import json
import socket
import subprocess
from typing import TYPE_CHECKING

import pytest
from git_porcelain.testing import git

from a2kay.owner import update as upd
from a2kay.owner.login_item import LoginItemError
from a2kay.transport.healthz import healthz_body
from a2kay.transport.readiness import Readiness
from a2kay.transport.version import build_identity

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

PLIST = "dev.a2kay.menubar.plist"


def _commit(repo: Path, name: str, text: str) -> None:
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", name)


@pytest.fixture
def origin(tmp_path: Path) -> Path:
    repo = tmp_path / "origin"
    repo.mkdir()
    git(repo, "init", "-qb", "main")
    _commit(repo, "tools/owner_install/owner_install.py", "")
    _commit(repo, "backend/src/a2kay/__init__.py", "")
    return repo


@pytest.fixture
def checkout(tmp_path: Path, origin: Path) -> Path:
    clone = tmp_path / "checkout"
    git(tmp_path, "clone", "-q", str(origin), str(clone))
    return clone


def _identity(repo: Path) -> str:
    return build_identity(package=repo / "backend" / "src" / "a2kay")


def _health(version: str, *, ready: bool = True, lock: str = "ok") -> upd.Health:
    return upd.Health.model_validate({"ready": ready, "version": version, "message": "indexing", "lock": {"state": lock}})


class FakeMachine:
    """The machine an update runs on: what it was asked to run, and the answers it gets back."""

    def __init__(self, tmp_path: Path, checkout: Path) -> None:
        self.checkout = checkout
        self.agents_dir = tmp_path / "LaunchAgents"
        self.agents_dir.mkdir()
        (self.agents_dir / PLIST).write_bytes(b"")
        self.commands: list[list[str]] = []
        self.said: list[str] = []
        self.now = 0.0
        self.install_code = 0
        self.launchctl_codes: dict[str, int] = {}
        #: The server's answers in order, the last one repeating; None is no answer.
        self.answers: list[Callable[[], upd.Health | None]] = [lambda: _health(_identity(checkout))]

    def run(self, cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        if cmd[0] != "launchctl":
            return upd.run_captured(cmd, cwd)
        self.commands.append(cmd)
        return subprocess.CompletedProcess(cmd, self.launchctl_codes.get(cmd[1], 0), "", "")

    def stream(self, cmd: list[str], cwd: Path) -> int:
        self.commands.append(cmd)
        return self.install_code

    def health(self, port: int) -> upd.Health | None:
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        return answer()

    def sleep(self, seconds: float) -> None:
        self.now += seconds

    def machine(self, platform: str = "darwin") -> upd.Machine:
        return upd.Machine(
            run=self.run,
            stream=self.stream,
            health=self.health,
            clock=lambda: self.now,
            sleep=self.sleep,
            say=self.said.append,
            platform=platform,
            agents_dir=self.agents_dir,
        )

    def installed(self) -> bool:
        return any(cmd[-1] == "install" for cmd in self.commands)

    def restarted(self) -> bool:
        return any(cmd[:3] == ["launchctl", "kickstart", "-k"] for cmd in self.commands)


@pytest.fixture
def fake(tmp_path: Path, checkout: Path) -> FakeMachine:
    return FakeMachine(tmp_path, checkout)


def _fails(fake: FakeMachine, words: str, platform: str = "darwin") -> str:
    with pytest.raises(upd.UpdateError, match=words) as refused:
        upd.update(fake.checkout, fake.machine(platform), wait=10)
    return str(refused.value)


def test_it_fast_forwards_installs_restarts_and_waits_for_the_new_build(fake: FakeMachine, origin: Path) -> None:
    old = _identity(fake.checkout)
    _commit(origin, "backend/src/a2kay/new.py", "")
    fake.answers = [lambda: None, lambda: _health(old), lambda: _health(_identity(origin), ready=False), lambda: _health(_identity(origin))]

    upd.update(fake.checkout, fake.machine(), wait=60)

    assert (fake.checkout / "backend/src/a2kay/new.py").is_file()
    assert fake.installed()
    assert fake.restarted()
    assert fake.commands[-1][-1].endswith("/dev.a2kay.menubar")
    assert fake.now > 0


def test_a_commit_outside_the_package_does_not_change_the_build_waited_for(fake: FakeMachine, origin: Path) -> None:
    old = _identity(fake.checkout)
    _commit(origin, "docs/note.md", "")
    fake.answers = [lambda: _health(old)]

    upd.update(fake.checkout, fake.machine(), wait=10)


@pytest.mark.parametrize(
    ("break_it", "words"),
    [
        (lambda repo: git(repo, "switch", "-qc", "topic"), "on branch 'topic', not main"),
        (lambda repo: (repo / "stray").write_text("x", encoding="utf-8"), "uncommitted changes"),
        (lambda repo: _commit(repo, "local.txt", "x"), "1 local commit"),
    ],
    ids=["branch", "dirty", "ahead"],
)
def test_a_checkout_that_is_not_a_clean_main_is_left_alone(fake: FakeMachine, break_it: Callable[[Path], object], words: str) -> None:
    _ = break_it(fake.checkout)

    _ = _fails(fake, words)

    assert not fake.installed()
    assert not fake.restarted()


@pytest.mark.parametrize("missing", ["plist", "loaded"])
def test_without_a_loaded_login_item_nothing_is_pulled(fake: FakeMachine, origin: Path, missing: str) -> None:
    _commit(origin, "backend/src/a2kay/new.py", "")
    if missing == "plist":
        (fake.agents_dir / PLIST).unlink()
    else:
        fake.launchctl_codes["print"] = 113

    _ = _fails(fake, "owner-login-item install")

    assert not (fake.checkout / "backend/src/a2kay/new.py").exists()
    assert not fake.installed()


def test_a_failed_install_restarts_nothing(fake: FakeMachine) -> None:
    fake.install_code = 1
    _ = _fails(fake, "install")
    assert not fake.restarted()


def test_a_refused_restart_is_a_failure(fake: FakeMachine) -> None:
    fake.launchctl_codes["kickstart"] = 3
    with pytest.raises(LoginItemError, match="kickstart refused"):
        upd.update(fake.checkout, fake.machine(), wait=10)


def test_a_server_that_never_answers_is_a_failure(fake: FakeMachine) -> None:
    fake.answers = [lambda: None]
    _ = _fails(fake, "no answer")


def test_a_server_still_on_the_old_build_is_a_failure(fake: FakeMachine) -> None:
    fake.answers = [lambda: _health("0.1.0+1.g0000000")]
    assert "0.1.0+1.g0000000" in _fails(fake, "another build")


def test_a_new_build_that_never_gets_ready_names_what_it_waits_for(fake: FakeMachine) -> None:
    fake.answers = [lambda: _health(_identity(fake.checkout), ready=False)]
    _ = _fails(fake, "not ready.*indexing")


@pytest.mark.parametrize("lock", ["drift", "unchecked"])
def test_an_environment_that_is_not_the_locks_is_a_failure(fake: FakeMachine, lock: str) -> None:
    fake.answers = [lambda: _health(_identity(fake.checkout), lock=lock)]
    _ = _fails(fake, "uv.lock")


@pytest.mark.parametrize("platform", ["linux", "win32"])
def test_without_launchd_it_updates_and_asks_for_the_restart(fake: FakeMachine, origin: Path, platform: str) -> None:
    _commit(origin, "backend/src/a2kay/new.py", "")
    (fake.agents_dir / PLIST).unlink()

    upd.update(fake.checkout, fake.machine(platform), wait=10)

    assert fake.installed()
    assert [cmd for cmd in fake.commands if cmd[0] == "launchctl"] == []
    assert "restart your a2kay server" in fake.said[-1]


def test_the_checkout_is_the_one_holding_this_code(tmp_path: Path, checkout: Path) -> None:
    module = checkout / "backend/src/a2kay/owner/update.py"
    assert upd.find_checkout(module) == checkout
    with pytest.raises(upd.UpdateError, match="not a checkout"):
        _ = upd.find_checkout(tmp_path / "site-packages/a2kay/owner/update.py")


def test_the_servers_own_health_reply_is_read() -> None:
    _status, body = healthz_body(Readiness(), "0.1.0+2.gabc1234", lambda: {"lock": {"state": "ok"}, "search": {}})

    health = upd.Health.model_validate_json(json.dumps(body))

    assert (health.ready, health.version, health.lock.state if health.lock else None) == (False, "0.1.0+2.gabc1234", "ok")


def test_a_port_nothing_listens_on_has_no_health() -> None:
    with socket.socket() as closed:
        closed.bind(("127.0.0.1", 0))
        port = closed.getsockname()[1]
    assert upd.read_health(port) is None
