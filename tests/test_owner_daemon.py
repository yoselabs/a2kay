"""The owner-daemon supervisor state machine (serve-owner-bridge §1).

The supervisor owns the shared `a2kay serve --transport http` daemon **out of
process**: a crash or an owner-conflict must leave the supervisor alive to report
it. These tests drive the state machine on a **fake child** + injected probe/clock —
no real server, no DuckDB — so the deep supervisor logic is verified GUI-free.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from a2kay.core.layout import VaultLayout
from a2kay.owner.daemon import DaemonState, Health, OwnerDaemon, _rotate_log
from a2kay.transport.server_token import resolve_server_token

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


class FakeProc:
    """A stand-in for the spawned child: `poll()` None while alive, else exit code."""

    def __init__(self, *, alive: bool = True, exit_code: int = 0, pid: int = 4242) -> None:
        self.alive = alive
        self.exit_code = exit_code
        self.pid = pid
        self.terminated = False
        self.killed = False
        self.waited = False

    def poll(self) -> int | None:
        return None if self.alive else self.exit_code

    def terminate(self) -> None:
        self.terminated = True
        self.alive = False

    def kill(self) -> None:
        self.killed = True
        self.alive = False

    def wait(self, timeout: float | None = None) -> int:
        self.waited = True
        return self.exit_code


class ScriptedProbe:
    """Returns queued `Health` values in order; repeats the last one forever."""

    def __init__(self, *health: Health) -> None:
        self._queue = list(health)
        self.calls = 0

    def __call__(self) -> Health:
        self.calls += 1
        if len(self._queue) > 1:
            return self._queue.pop(0)
        return self._queue[0]


class FakeClock:
    def __init__(self, *times: float) -> None:
        self._it = iter(times)

    def __call__(self) -> float:
        return next(self._it, 999.0)


def _daemon(proc: FakeProc, probe: ScriptedProbe, **kw: object) -> OwnerDaemon:
    """A supervisor wired to a fake child + scripted probe; no real spawn/DuckDB.

    Defaults to a single-child ``spawn``; pass ``spawn=`` to script respawns.
    """
    kw.setdefault("spawn", lambda: proc)
    return OwnerDaemon(
        instance="default",
        port=8000,
        child_command=["true"],
        probe=probe,
        sleep=lambda _s: None,
        **kw,  # type: ignore[arg-type]
    )


def test_start_success_transitions_to_up() -> None:
    proc = FakeProc(alive=True)
    d = _daemon(proc, ScriptedProbe(Health("up", version="0.1.0+9.gabc")))
    assert d.start() is DaemonState.up
    assert d.state is DaemonState.up
    assert d.version == "0.1.0+9.gabc"


def test_spawn_failure_settles_down_without_raising() -> None:
    def boom() -> FakeProc:
        msg = "no exec"
        raise OSError(msg)

    d = OwnerDaemon(
        instance="default",
        port=8000,
        child_command=["true"],
        spawn=boom,
        probe=ScriptedProbe(Health("down")),
        sleep=lambda _s: None,
    )
    assert d.start() is DaemonState.down
    assert d.reason and "no exec" in d.reason


def test_owner_conflict_child_exit_is_reported_not_fatal(tmp_path: Path) -> None:
    # The child prints the OwnerConflictError and exits 1; the supervisor reads its
    # log tail and settles `down` with the "another owner" reason — it does not raise.
    log = tmp_path / "daemon.log"
    log.write_text("a2kay: OwnerConflictError: another live process already owns this vault\n")
    proc = FakeProc(alive=False, exit_code=1)
    d = _daemon(proc, ScriptedProbe(Health("up")), log_path=log)
    assert d.start() is DaemonState.conflict  # a lock we cannot win — its own terminal state
    assert d.reason == "another owner already holds this vault"


def test_startup_timeout_kills_child_and_reports(tmp_path: Path) -> None:
    proc = FakeProc(alive=True)
    d = _daemon(
        proc,
        ScriptedProbe(Health("down", reason="unreachable")),
        log_path=tmp_path / "daemon.log",
        startup_timeout=1.0,
        clock=FakeClock(0.0, 0.0, 5.0),  # deadline=1.0; one probe, then past deadline
    )
    assert d.start() is DaemonState.down
    assert d.reason and "tim" in d.reason.lower()
    assert proc.terminated  # a stuck child is torn down, not left orphaned


def test_poll_detects_child_death() -> None:
    proc = FakeProc(alive=True)
    d = _daemon(proc, ScriptedProbe(Health("up")))
    assert d.start() is DaemonState.up
    proc.alive = False  # the daemon died out from under us
    proc.exit_code = 137
    assert d.poll_once().status == "down"
    assert d.state is DaemonState.down


def test_poll_surfaces_version_skew_without_restarting() -> None:
    proc = FakeProc(alive=True)
    probe = ScriptedProbe(Health("up", version="0.1.0+9"), Health("skewed", version="0.1.0+8", reason="server is older"))
    d = _daemon(proc, probe)
    assert d.start() is DaemonState.up
    assert d.poll_once().status == "skewed"
    assert d.state is DaemonState.skewed
    assert proc.alive is True  # never auto-restart a server others may be attached to
    assert not proc.terminated


def test_stop_is_graceful_then_idle() -> None:
    proc = FakeProc(alive=True)
    d = _daemon(proc, ScriptedProbe(Health("up")))
    d.start()
    assert d.stop() is DaemonState.idle
    assert proc.terminated  # SIGTERM → serve lifespan runs Invariant-D teardown
    assert not proc.killed  # not a hard SIGKILL
    assert proc.waited


def test_token_and_snippet_read_the_injected_layout(tmp_path: Path) -> None:
    # The menu's "Copy token" / "Copy snippet" talk only to the supervisor; both read
    # the daemon's own layout (injected here so no real ~/.config is touched).
    layout = VaultLayout.resolve("default", tmp_path / "vault", tmp_path / "config")
    d = OwnerDaemon(instance="default", port=8000, layout=layout, spawn=FakeProc, probe=ScriptedProbe(Health("up")))
    assert d.token() == resolve_server_token(layout)
    snippet = json.loads(d.attach_snippet())
    assert snippet["mcpServers"]["a2kay"]["headers"]["X-A2kay-Token"] == d.token()
    assert snippet["mcpServers"]["a2kay"]["url"] == "http://127.0.0.1:8000/mcp/"


def test_child_is_spawned_in_the_vault_root_not_cwd(tmp_path: Path, monkeypatch) -> None:
    # A macOS .app launches with cwd=/, so the daemon MUST spawn `serve` in its
    # configured vault — otherwise serve scaffolds `/.a2kay` on the read-only root.
    vault = tmp_path / "vault"
    vault.mkdir()
    recorded: dict[str, object] = {}

    class _Popen:
        def __init__(self, *_a: object, **kw: object) -> None:
            recorded.update(kw)
            self.pid = 1

        def poll(self) -> int | None:
            return None

    monkeypatch.setattr("subprocess.Popen", _Popen)
    d = OwnerDaemon(vault_root=vault, log_path=tmp_path / "daemon.log")
    d._default_spawn()
    assert recorded["cwd"] == vault
    # And the vault is pinned on the command line too, so cwd is not the only guard
    # (uv run --project / a .app both move cwd out from under us).
    cmd = d.default_child_command()
    assert "--vault" in cmd
    assert cmd[cmd.index("--vault") + 1] == str(vault)


def test_child_command_omits_vault_flag_when_unset() -> None:
    cmd = OwnerDaemon().default_child_command()
    assert "--vault" not in cmd  # cwd convention preserved for the plain CLI case


def test_log_rotates_so_each_run_starts_clean(tmp_path: Path) -> None:
    log = tmp_path / "daemon.log"
    log.write_text("run A\n")
    _rotate_log(log)  # run A rolls to .1
    log.write_text("run B\n")
    _rotate_log(log)  # run B → .1, run A → .2
    log.write_text("run C\n")

    assert log.read_text() == "run C\n"  # current run is clean
    assert (tmp_path / "daemon.log.1").read_text() == "run B\n"
    assert (tmp_path / "daemon.log.2").read_text() == "run A\n"
    _rotate_log(log)  # run C → .1, B → .2, and the oldest (A) is dropped
    assert not (tmp_path / "daemon.log.3").exists()
    assert (tmp_path / "daemon.log.2").read_text() == "run B\n"


class MutClock:
    """A clock whose time the test advances by hand between supervise() ticks."""

    def __init__(self, t: float = 0.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


def _counting_spawn(procs: list[FakeProc]) -> tuple[Callable[[], FakeProc], list[FakeProc]]:
    """A spawn that hands out the queued procs in order, recording what it spawned."""
    spawned: list[FakeProc] = []

    def spawn() -> FakeProc:
        p = procs[len(spawned)]
        spawned.append(p)
        return p

    return spawn, spawned


def test_supervise_respawns_a_crashed_child() -> None:
    # up → the child dies from a crash (recoverable) → supervise() brings it back with
    # no human interaction.
    spawn, spawned = _counting_spawn([FakeProc(alive=True), FakeProc(alive=True)])
    d = _daemon(FakeProc(), ScriptedProbe(Health("up")), spawn=spawn, clock=MutClock())
    assert d.start() is DaemonState.up
    spawned[0].alive = False
    spawned[0].exit_code = 137  # crashed out from under us
    assert d.supervise() is DaemonState.up
    assert len(spawned) == 2  # a fresh child was spawned
    assert spawned[1].alive


def test_supervise_bounds_a_crash_loop_but_retries_next_window() -> None:
    # A child that dies on every respawn must be rate-limited to `budget` respawns per
    # rolling window, then settle `down` legibly — not storm. After the window clears,
    # supervision is allowed to try again (transient badness self-heals eventually).
    clock = MutClock(0.0)
    spawn, spawned = _counting_spawn([FakeProc(alive=False, exit_code=1) for _ in range(20)])
    d = _daemon(
        FakeProc(),
        ScriptedProbe(Health("up")),
        spawn=spawn,
        clock=clock,
        restart_budget=3,
        restart_window=60.0,
        restart_base=1.0,
        restart_cap=30.0,
    )
    assert d.start() is DaemonState.down  # first child is already dead
    in_setup = len(spawned)
    # Drive supervise() forward within one window; respawns are backoff-spaced.
    for t in (0.0, 1.0, 3.0, 7.0, 8.0, 15.0):
        clock.t = t
        d.supervise()
    respawns = len(spawned) - in_setup
    assert respawns == 3  # exactly the budget, within the window
    assert d.state is DaemonState.down
    assert d.reason and "budget exhausted" in d.reason
    # Past the window, the budget refreshes and it may try again.
    clock.t = 100.0
    d.supervise()
    assert len(spawned) - in_setup == 4


def test_supervise_never_restarts_an_owner_conflict(tmp_path: Path) -> None:
    log = tmp_path / "daemon.log"
    log.write_text("a2kay: OwnerConflictError: another live process already owns this vault\n")
    spawn, spawned = _counting_spawn([FakeProc(alive=False, exit_code=1) for _ in range(5)])
    d = _daemon(FakeProc(), ScriptedProbe(Health("up")), spawn=spawn, log_path=log, clock=MutClock())
    assert d.start() is DaemonState.conflict
    after_start = len(spawned)
    for t in (0.0, 5.0, 100.0):
        d._clock = MutClock(t)
        assert d.supervise() is DaemonState.conflict
    assert len(spawned) == after_start  # a respawn could never win the lock — none attempted


def test_supervise_leaves_version_skew_untouched() -> None:
    spawn, spawned = _counting_spawn([FakeProc(alive=True)])
    probe = ScriptedProbe(Health("up", version="0.1.0+9"), Health("skewed", version="0.1.0+8", reason="older"))
    d = _daemon(FakeProc(), probe, spawn=spawn, clock=MutClock())
    assert d.start() is DaemonState.up
    assert d.supervise() is DaemonState.skewed
    assert d.supervise() is DaemonState.skewed
    assert len(spawned) == 1  # never respawned — other sessions may be attached
    assert spawned[0].alive


def test_poll_once_has_no_respawn_side_effect() -> None:
    spawn, spawned = _counting_spawn([FakeProc(alive=True)])
    d = _daemon(FakeProc(), ScriptedProbe(Health("up")), spawn=spawn, clock=MutClock())
    d.start()
    spawned[0].alive = False
    spawned[0].exit_code = 1
    assert d.poll_once().status == "down"
    assert len(spawned) == 1  # poll_once() reads health only; it never spawns


def test_supervise_resets_restart_budget_after_recovery() -> None:
    # Two crashes, a recovery, then two more crashes must NOT accumulate toward the cap:
    # a healthy `up` forgives the past so an isolated crash never exhausts the budget.
    clock = MutClock(0.0)
    procs = [
        FakeProc(alive=False, exit_code=1),  # start: dead
        FakeProc(alive=False, exit_code=1),  # respawn 1: dead
        FakeProc(alive=True),  # respawn 2: healthy
    ]
    spawn, _spawned = _counting_spawn(procs)
    d = _daemon(FakeProc(), ScriptedProbe(Health("up")), spawn=spawn, clock=clock, restart_budget=2, restart_window=60.0)
    d.start()  # dead
    clock.t = 0.0
    d.supervise()  # respawn 1 (dead)
    clock.t = 5.0
    d.supervise()  # respawn 2 (healthy) → up
    assert d.state is DaemonState.up
    clock.t = 6.0
    d.supervise()  # a confirming poll sees sustained health and forgives the past
    assert d.state is DaemonState.up
    assert d._restart_times == []  # budget reset — an isolated crash never accumulates


def test_restart_stops_then_starts_a_fresh_child() -> None:
    procs = [FakeProc(alive=True), FakeProc(alive=True)]
    spawned: list[FakeProc] = []

    def spawn() -> FakeProc:
        p = procs[len(spawned)]
        spawned.append(p)
        return p

    d = OwnerDaemon(
        instance="default",
        port=8000,
        child_command=["true"],
        spawn=spawn,
        probe=ScriptedProbe(Health("up")),
        sleep=lambda _s: None,
    )
    d.start()
    assert d.restart() is DaemonState.up
    assert len(spawned) == 2
    assert spawned[0].terminated  # old child torn down
    assert spawned[1].alive  # new child running


# --- unresponsive: a live child is never respawned (unblock-the-loop D3) ----------------


def test_a_live_child_that_stops_answering_is_unresponsive_and_not_respawned() -> None:
    spawn, spawned = _counting_spawn([FakeProc(alive=True), FakeProc(alive=True)])
    probe = ScriptedProbe(Health("up"), Health("down", reason="probe timed out"))
    d = _daemon(FakeProc(), probe, spawn=spawn, clock=MutClock())
    assert d.start() is DaemonState.up
    for _ in range(3):
        assert d.supervise() is DaemonState.unresponsive
    assert len(spawned) == 1  # no second child: it could only lose the owner lock
    assert spawned[0].alive


def test_an_unresponsive_child_that_answers_again_is_up_with_the_budget_reset() -> None:
    spawn, spawned = _counting_spawn([FakeProc(alive=True)])
    probe = ScriptedProbe(Health("up"), Health("down"), Health("down"), Health("up"))
    d = _daemon(FakeProc(), probe, spawn=spawn, clock=MutClock())
    d.start()
    d._restart_times = [0.0]
    assert d.supervise() is DaemonState.unresponsive
    assert d.supervise() is DaemonState.unresponsive
    assert d.supervise() is DaemonState.up
    assert d._restart_times == []
    assert len(spawned) == 1


def test_an_unresponsive_child_that_exits_is_respawned() -> None:
    spawn, spawned = _counting_spawn([FakeProc(alive=True), FakeProc(alive=True)])
    probe = ScriptedProbe(Health("up"), Health("down"), Health("up"))
    d = _daemon(FakeProc(), probe, spawn=spawn, clock=MutClock())
    d.start()
    assert d.supervise() is DaemonState.unresponsive
    spawned[0].alive = False
    spawned[0].exit_code = 137
    assert d.supervise() is DaemonState.up
    assert len(spawned) == 2


def test_start_never_spawns_over_a_live_child() -> None:
    spawn, spawned = _counting_spawn([FakeProc(alive=True), FakeProc(alive=True)])
    d = _daemon(FakeProc(), ScriptedProbe(Health("up"), Health("down")), spawn=spawn, clock=MutClock())
    d.start()
    d.supervise()  # unresponsive
    assert d.start() is DaemonState.unresponsive
    assert len(spawned) == 1
