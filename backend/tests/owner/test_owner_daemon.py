"""The owner daemon's own policy over the shelf supervisor (serve-owner-bridge §1).

The lifecycle — start timeout, graceful stop, restart budget, backoff, unresponsive —
is `any_proc.supervise` and tested there. What is a2kay's is tested here: an exit whose
log names another owner is `conflict` and never respawned, a version skew is `skewed`,
the serve command pins the vault, and the menu's snippet reads the layout.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from datetime import datetime
from typing import TYPE_CHECKING, override

import pytest

from a2kay.core.ports import DEFAULT_PORT
from a2kay.core.vault.layout import VaultLayout
from a2kay.owner.daemon import LOG_MAX_BYTES, DaemonState, Health, OwnerDaemon, stage_health
from tests._helpers import as_list

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

# What `a2kay serve` really prints when another session holds the vault's owner lock.
_CONFLICT_LINE = (
    "a2kay: a2kay is already serving vault /vault in another session (that process holds the "
    "write lock). Only one session per vault is supported until multi-session (local-owner) "
    "serving lands.\n"
)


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


def test_owner_conflict_child_exit_is_reported_not_fatal(tmp_path: Path) -> None:
    # The child prints the owner lock's refusal and exits 1; the supervisor reads its
    # log tail and settles `conflict` with the "another owner" reason — it does not raise.
    log = tmp_path / "daemon.log"
    log.write_text(_CONFLICT_LINE)
    proc = FakeProc(alive=False, exit_code=1)
    d = _daemon(proc, ScriptedProbe(Health("up")), log_path=log)
    assert d.start() is DaemonState.conflict  # a lock we cannot win — its own terminal state
    assert d.reason == "another owner already holds this vault"


def test_any_other_exit_is_down_with_the_log_s_last_line(tmp_path: Path) -> None:
    log = tmp_path / "daemon.log"
    log.write_text("starting\nTraceback: boom\n\n")
    d = _daemon(FakeProc(alive=False, exit_code=2), ScriptedProbe(Health("up")), log_path=log)
    assert d.start() is DaemonState.down
    assert d.reason == "daemon exited (code 2): Traceback: boom"


def test_poll_surfaces_version_skew_without_restarting() -> None:
    proc = FakeProc(alive=True)
    probe = ScriptedProbe(Health("up", version="0.1.0+9"), Health("skewed", version="0.1.0+8", reason="server is older"))
    d = _daemon(proc, probe)
    assert d.start() is DaemonState.up
    assert d.poll_once().status == "skewed"
    assert d.state is DaemonState.skewed
    assert proc.alive is True  # never auto-restart a server others may be attached to
    assert not proc.terminated


def test_the_snippet_reads_the_daemons_address(tmp_path: Path) -> None:
    # The menu's "Copy snippet" talks only to the supervisor (layout injected: no real ~/.config).
    layout = VaultLayout.resolve("default", tmp_path / "vault", tmp_path / "config")
    d = OwnerDaemon(instance="default", port=8000, layout=layout, spawn=FakeProc, probe=ScriptedProbe(Health("up")))
    snippet = json.loads(d.attach_snippet())
    assert "headers" not in snippet["mcpServers"]["a2kay"]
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


def test_supervise_never_restarts_an_owner_conflict(tmp_path: Path) -> None:
    log = tmp_path / "daemon.log"
    log.write_text(_CONFLICT_LINE)
    spawn, spawned = _counting_spawn([FakeProc(alive=False, exit_code=1) for _ in range(5)])
    clock = MutClock()
    d = _daemon(FakeProc(), ScriptedProbe(Health("up")), spawn=spawn, log_path=log, clock=clock)
    assert d.start() is DaemonState.conflict
    after_start = len(spawned)
    for t in (0.0, 5.0, 100.0):
        clock.t = t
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


_PULLING = "pulling 3 model file(s), 2288.8 MB"
_RECOVERING = "committing what the last run left"


@pytest.mark.parametrize(
    ("body", "health"),
    [
        (
            {"ready": False, "stage": "models", "message": _PULLING, "progress": {"done": 120_000_000, "total": 2_288_800_000}},
            Health("starting", version="1.0", reason=f"models: {_PULLING} (5%)"),
        ),
        (
            {"ready": False, "stage": "recovering", "message": _RECOVERING},
            Health("starting", version="1.0", reason=f"recovering: {_RECOVERING}"),
        ),
        (
            {"ready": False, "stage": "refused", "message": "no vault at /vault"},
            Health("down", version="1.0", reason="refused: no vault at /vault"),
        ),
        (
            {"ready": True, "stage": "ready", "message": "ready"},
            Health("down", version="1.0", reason="ready on /healthz but the agent surface does not answer"),
        ),
        ({"unexpected": 1}, Health("down", reason="/healthz answered without a stage")),
    ],
)
def test_a_healthz_stage_short_of_ready_is_starting_with_what_it_waits_for(body: dict[str, object], health: Health) -> None:
    """A server pulling models or recovering answers /healthz but not MCP: it is starting, not down (a2kay-k2pq)."""
    assert stage_health({**body, "version": "1.0"} if "stage" in body else body) == health


def test_the_probe_reads_the_stage_off_healthz_when_the_agent_surface_does_not_answer(tmp_path: Path) -> None:
    """A real loopback server answering every path 503 with a stage, as serve does before it publishes MCP."""
    import http.server  # noqa: PLC0415
    import threading  # noqa: PLC0415

    body = json.dumps({"ready": False, "stage": "models", "message": _PULLING, "version": "1.0"}).encode()

    class _Stage(http.server.BaseHTTPRequestHandler):
        def _answer(self) -> None:
            self.send_response(503)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            _ = self.wfile.write(body)

        do_GET = do_POST = _answer  # noqa: N815 — http.server's own spelling

        @override
        def log_message(self, format: str, *args: object) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Stage)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        layout = VaultLayout.resolve("default", tmp_path / "vault", tmp_path / "config")
        daemon = OwnerDaemon(port=server.server_address[1], layout=layout, spawn=FakeProc)
        assert daemon._default_probe() == Health("starting", version="1.0", reason=f"models: {_PULLING}")
    finally:
        server.shutdown()
        server.server_close()


def test_the_probe_gives_up_on_a_server_that_accepts_and_never_answers(tmp_path: Path) -> None:
    """a2kay-a0ga: a hung server (its loop blocked) still accepts the connection; the probe waited for it for ever and the
    tray kept its last glyph. The probe must end within its bound and read the server as down (unresponsive)."""
    import socket  # noqa: PLC0415
    import threading  # noqa: PLC0415
    import time  # noqa: PLC0415

    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(8)
    held: list[socket.socket] = []

    def accept_and_stay_silent() -> None:
        while True:
            try:
                held.append(listener.accept()[0])
            except OSError:
                return

    threading.Thread(target=accept_and_stay_silent, daemon=True).start()
    try:
        layout = VaultLayout.resolve("default", tmp_path / "vault", tmp_path / "config")
        daemon = OwnerDaemon(port=listener.getsockname()[1], layout=layout, spawn=FakeProc)
        started = time.monotonic()
        health = daemon._default_probe()
        took = time.monotonic() - started
    finally:
        listener.close()
        for conn in held:
            conn.close()
    assert health.status == "down"
    assert took < 15, f"the probe waited {took:.0f} s on a silent server"


def _spawn_with_fake_popen(d: OwnerDaemon, monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    seen: dict[str, object] = {}

    class _Popen:
        def __init__(self, cmd: list[str], **kw: object) -> None:
            self.pid = 1
            seen["cmd"] = cmd
            seen.update(kw)

        def poll(self) -> int | None:
            return None

    monkeypatch.setattr("subprocess.Popen", _Popen)
    d._default_spawn()
    return seen


def test_the_server_writes_daemon_log_itself_and_the_tray_keeps_only_the_crash_log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Two writers never share a file: the server owns daemon.log (it rolls it daily); the tray owns daemon.crash.log,
    # which takes what the server's stderr says outside the logger (a traceback, a native library's message).
    vault = tmp_path / "vault"
    vault.mkdir()
    log = tmp_path / "daemon.log"
    log.write_text("2026-10-22T09:00:00+00:00 a2kay: ready\n")
    d = OwnerDaemon(vault_root=vault, log_path=log)
    seen = _spawn_with_fake_popen(d, monkeypatch)
    cmd = as_list(seen["cmd"])
    assert cmd[cmd.index("--log-file") + 1] == str(log)
    assert seen["stdout"] == subprocess.DEVNULL  # the logger's lines are in daemon.log, not twice
    assert log.read_text() == "2026-10-22T09:00:00+00:00 a2kay: ready\n"  # the tray never touches it


def test_the_crash_log_is_appended_across_starts_and_each_start_is_stamped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    crash = tmp_path / "daemon.crash.log"
    crash.write_text("Traceback: the first run\n")
    d = OwnerDaemon(vault_root=vault, log_path=tmp_path / "daemon.log")
    _spawn_with_fake_popen(d, monkeypatch)
    _spawn_with_fake_popen(d, monkeypatch)
    lines = crash.read_text().splitlines()
    assert lines[0] == "Traceback: the first run"  # never truncated
    starts = [line for line in lines if line.startswith("=== a2kay daemon start ")]
    assert len(starts) == 2
    for line in starts:
        found = re.match(r"=== a2kay daemon start (\S+): vault=", line)
        assert found is not None
        assert datetime.fromisoformat(found.group(1)).utcoffset() is not None
    assert not crash.with_name("daemon.crash.log.1").exists()  # small: no roll


def test_a_crash_log_over_the_size_cap_rolls_at_start_and_keeps_three_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    crash = tmp_path / "daemon.crash.log"
    d = OwnerDaemon(vault_root=vault, log_path=tmp_path / "daemon.log")
    for generation in ("one", "two", "three"):
        crash.write_text(generation.ljust(LOG_MAX_BYTES + 1, "."))
        _spawn_with_fake_popen(d, monkeypatch)
    assert crash.read_text().startswith("=== a2kay daemon start ")  # the new run's log is fresh
    assert crash.with_name("daemon.crash.log.1").read_text().startswith("three")
    assert crash.with_name("daemon.crash.log.2").read_text().startswith("two")
    assert not crash.with_name("daemon.crash.log.3").exists()  # "one" fell off: three files in all


def test_a_running_servers_crash_log_and_the_trays_log_are_rolled_on_the_supervisor_tick_when_over_their_cap(tmp_path: Path) -> None:
    # a2kay-x7xr: the tray holds daemon.crash.log (the child's stderr) and login-item.log open, so neither can wait for the next start.
    log = tmp_path / "daemon.log"
    crash, tray_log = tmp_path / "daemon.crash.log", tmp_path / "login-item.log"
    d = _daemon(FakeProc(), ScriptedProbe(Health("up")), log_path=log)
    d.start()
    log.write_text("d" * (LOG_MAX_BYTES + 1))
    crash.write_text("c" * (LOG_MAX_BYTES + 1))
    tray_log.write_text("t" * (LOG_MAX_BYTES + 1))
    d.supervise()
    assert crash.stat().st_size == 0
    assert crash.with_name("daemon.crash.log.1").stat().st_size == LOG_MAX_BYTES + 1
    assert tray_log.stat().st_size == 0
    assert tray_log.with_name("login-item.log.1").stat().st_size == LOG_MAX_BYTES + 1
    assert log.stat().st_size == LOG_MAX_BYTES + 1  # the server's own file is the server's to roll


def test_an_early_exit_is_read_from_the_crash_log_and_the_server_s_log_together(tmp_path: Path) -> None:
    log, crash = tmp_path / "daemon.log", tmp_path / "daemon.crash.log"
    log.write_text("2026-11-17T09:00:00.000+03:00 a2kay: refused: the vault is in format 99\n")
    crash.write_text(_CONFLICT_LINE)
    os.utime(log, (1, 1))  # the crash log is the newer of the two
    d = _daemon(FakeProc(alive=False, exit_code=1), ScriptedProbe(Health("up")), log_path=log)
    d.start()
    assert d.state is DaemonState.conflict
    crash.write_text("")
    os.utime(crash, (1, 1))
    os.utime(log, None)  # now the server's own log is the newer: its last line is the reason
    d2 = _daemon(FakeProc(alive=False, exit_code=1), ScriptedProbe(Health("up")), log_path=log)
    d2.start()
    assert d2.reason is not None
    assert "refused: the vault is in format 99" in d2.reason


def test_open_logs_builds_the_recent_view_beside_the_log(tmp_path: Path) -> None:
    log = tmp_path / "daemon.log"
    log.write_text("2026-11-17T09:00:00.000+03:00 a2kay: ready\n")
    d = _daemon(FakeProc(), ScriptedProbe(Health("up")), log_path=log)
    view = d.recent_log()
    assert view is not None
    assert view.read_text() == "2026-11-17T09:00:00.000+03:00 a2kay: ready\n"
    assert view != log


def test_the_default_port_is_a2kays_own_and_the_ui_lives_on_it() -> None:
    # 8000 is every web and API dev tool's port; a2kay claims one of its own, once, for the agent endpoint and the UI alike.
    assert DEFAULT_PORT != 8000
    d = OwnerDaemon(spawn=FakeProc, probe=ScriptedProbe(Health("up")))
    assert d.port == DEFAULT_PORT
    assert d.ui_url() == f"http://127.0.0.1:{DEFAULT_PORT}/ui/"
    assert OwnerDaemon(host="localhost", port=9123).ui_url() == "http://localhost:9123/ui/"
