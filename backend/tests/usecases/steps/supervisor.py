from __future__ import annotations

import dataclasses
import fcntl
import os
from dataclasses import dataclass, field
from datetime import timedelta
from typing import TYPE_CHECKING

from pytest_bdd import given, parsers, when

from a2kay.core.typed_errors import OwnerConflictError
from a2kay.core.vault.owner_lock import OwnerLock
from a2kay.menubar.state_view import menu_model
from a2kay.menubar.work_notices import WarningMonitor
from a2kay.owner.daemon import Health, OwnerDaemon, stage_health
from a2kay.wire.models.intro import IntroResult

if TYPE_CHECKING:
    from collections.abc import Callable

    from a2kay.wire.models.intro import JobWarning
    from tests.usecases.conftest import Agent


@dataclass
class _WarningMenu:
    monitor: WarningMonitor
    notifications: list[str]
    read: Callable[[], list[JobWarning]]


@given("a menu bar watching job warnings", target_fixture="warning_menu")
def _warning_menu(agent: Agent) -> _WarningMenu:
    notifications: list[str] = []

    def read() -> list[JobWarning]:
        return IntroResult.model_validate(agent.call("intro", {"view": "stats"})).warnings

    monitor = WarningMonitor(agent.root / "menubar-warnings.json", read, notifications.append)
    menu = _WarningMenu(monitor, notifications, read)
    agent.extra["menu bar"] = lambda: {"warning_lines": menu.monitor.lines, "notification_count": len(notifications)}
    return menu


@when("the menu bar checks job warnings")
def _poll_warnings(warning_menu: _WarningMenu) -> None:
    warning_menu.monitor.poll()


@when("the menu bar restarts its warning watcher")
def _restart_warnings(agent: Agent, warning_menu: _WarningMenu) -> None:
    warning_menu.monitor = WarningMonitor(agent.root / "menubar-warnings.json", warning_menu.read, warning_menu.notifications.append)


class _Child:
    def __init__(self, *, alive: bool) -> None:
        self.code: int | None = None if alive else 1

    def poll(self) -> int | None:
        return self.code

    def terminate(self) -> None:
        self.code = self.code if self.code is not None else -15

    def kill(self) -> None:
        self.terminate()

    def wait(self, timeout: float | None = None) -> int:
        return self.code or 0


@dataclass
class _Supervised:
    daemon: OwnerDaemon
    dies_on_start: bool
    answering: bool = True
    stage: str | None = None
    children: list[_Child] = field(default_factory=list)


def _supervised(agent: Agent) -> _Supervised:
    found = agent.extra.get("supervised")
    assert isinstance(found, _Supervised), "no supervised server"
    return found


@given(parsers.re(r"a supervised server that (?P<behaviour>comes up|dies on every start|pulls its models before it comes up)"))
def _supervised_server(agent: Agent, behaviour: str) -> None:
    log = agent.root / "daemon.log"
    holder: dict[str, _Supervised] = {}

    def spawn() -> _Child:
        sup = holder["it"]
        log.write_text("", encoding="utf-8")
        child = _Child(alive=not sup.dies_on_start)
        sup.children.append(child)
        return child

    def probe() -> Health:
        sup = holder["it"]
        if sup.stage is not None:
            progress = {"done": 120_000_000, "total": 2_288_800_000}
            return stage_health({"ready": False, "stage": "models", "message": sup.stage, "progress": progress})
        return Health("up", version="test") if sup.answering else Health("down", reason="probe timed out")

    def sleep(seconds: float) -> None:
        agent.clock.offset += timedelta(seconds=seconds)

    daemon = OwnerDaemon(
        vault_root=agent.vault,
        log_path=log,
        spawn=spawn,
        probe=probe,
        sleep=sleep,
        clock=lambda: agent.clock.now().timestamp(),
    )
    pulling = "pulling 3 model file(s), 2288.8 MB" if behaviour.startswith("pulls") else None
    holder["it"] = _Supervised(daemon=daemon, dies_on_start=behaviour == "dies on every start", stage=pulling)
    agent.extra["supervised"] = holder["it"]
    agent.extra["server start count"] = lambda: len(holder["it"].children)

    def menu_bar() -> dict[str, object]:
        return {**dataclasses.asdict(menu_model(daemon.state, version=daemon.version, reason=daemon.reason))}

    agent.extra["menu bar"] = menu_bar


def _conflict_message(agent: Agent) -> str:
    lock = agent.root / "conflict.lock"
    held = os.open(lock, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(held, fcntl.LOCK_EX)
        try:
            OwnerLock.acquire(lock, vault=agent.vault).release()
        except OwnerConflictError as exc:
            return str(exc)
        msg = "the lock was not refused"
        raise AssertionError(msg)
    finally:
        os.close(held)


@when("the server finishes pulling its models")
def _models_pulled(agent: Agent) -> None:
    _supervised(agent).stage = None


@when("the owner starts the server from the menu bar")
def _start(agent: Agent) -> None:
    _supervised(agent).daemon.start()


@when(parsers.re(r"the server (?P<event>stops answering|process dies|process exits because another owner holds the vault)$"))
def _child_event(agent: Agent, event: str) -> None:
    sup = _supervised(agent)
    if event == "stops answering":
        sup.answering = False
        return
    child = sup.children[-1]
    if event == "process exits because another owner holds the vault":
        log = sup.daemon.log_path()
        assert log is not None
        log.write_text(f"a2kay: {_conflict_message(agent)}\n", encoding="utf-8")
    child.code = 1


@when(parsers.re(r"the supervisor checks the server (?:(?P<once>once)|every second for (?P<seconds>\d+) seconds)"))
def _checks(agent: Agent, once: str | None, seconds: str | None) -> None:
    daemon = _supervised(agent).daemon
    if once:
        daemon.supervise()
        return
    for _ in range(int(seconds or 0)):
        agent.clock.offset += timedelta(seconds=1)
        daemon.supervise()
