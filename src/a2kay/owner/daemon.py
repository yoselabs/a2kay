"""Out-of-process supervisor for the shared a2kay serve daemon (serve-owner-bridge).

The shared-server mechanism ships already (`a2kay serve --transport http` + the
token gate + `a2kay status` + the version-skew handshake). This is the missing
*lifecycle owner*: a supervisor that spawns `a2kay serve` as a **child process**
(never in-process — an owner-conflict or crash must leave the supervisor
alive to report it), decides `up`/`down`/`skewed` through the **same** status path
a human's `a2kay status` uses, and stops it gracefully so serve's lifespan runs
Invariant-D teardown before exit.

This module is the deep, GUI-free core: `start`/`stop`/`restart`/`poll_once` +
an observable `state`. The `rumps` menu-bar shell is a thin face over it (it only
maps `state` → icon and clicks → these methods); everything testable lives here.
"""

from __future__ import annotations

import sys
import time
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from a2kay.core.layout import VaultLayout

# How much of the child's log tail to scan when explaining an early exit.
_LOG_TAIL_BYTES = 4096


class DaemonState(StrEnum):
    """The supervised daemon's lifecycle state (the icon reflects this)."""

    idle = "idle"
    starting = "starting"
    up = "up"
    #: Alive but not answering its probe. Never respawned: a second child could only
    #: lose the owner lock, and the respawn rotated the log under the live one.
    unresponsive = "unresponsive"
    down = "down"
    skewed = "skewed"
    conflict = "conflict"
    stopping = "stopping"


@dataclass(frozen=True)
class Health:
    """One health verdict: reachable+current, unreachable, skewed, or owner-conflict."""

    status: str  # "up" | "down" | "skewed" | "conflict"
    version: str | None = None
    reason: str | None = None


def _rotate_log(path: Path, keep: int = 2) -> None:
    """Roll ``daemon.log`` → ``.1`` → ``.2`` (dropping the oldest) before a fresh run.

    The daemon log is opened truncating on each spawn so a run's log holds only that
    run; the previous ``keep`` runs are retained as numbered backups for debugging.
    A no-op when nothing has been written yet.
    """
    if not path.exists():
        return
    oldest = path.with_name(f"{path.name}.{keep}")
    oldest.unlink(missing_ok=True)
    for i in range(keep - 1, 0, -1):
        src = path.with_name(f"{path.name}.{i}")
        if src.exists():
            src.rename(path.with_name(f"{path.name}.{i + 1}"))
    path.rename(path.with_name(f"{path.name}.1"))


class _ChildProcess(Protocol):
    """The slice of ``subprocess.Popen`` (and the test fake) the supervisor uses."""

    def poll(self) -> int | None: ...
    def terminate(self) -> None: ...
    def kill(self) -> None: ...
    def wait(self, timeout: float | None = ...) -> int: ...


class OwnerDaemon:
    """Supervises one `a2kay serve --transport http` child for an instance.

    All external effects are injectable so the state machine is unit-tested with a
    fake child + scripted probe: ``spawn`` returns a process-like object (default
    ``subprocess.Popen`` of ``child_command``), ``probe`` returns a :class:`Health`
    (default the real loopback status probe), and ``sleep``/``clock`` drive the
    startup poll loop.
    """

    def __init__(
        self,
        *,
        instance: str = "default",
        host: str = "127.0.0.1",
        port: int = 8000,
        vault_root: Path | None = None,
        layout: VaultLayout | None = None,
        child_command: Sequence[str] | None = None,
        log_path: Path | None = None,
        spawn: Callable[[], _ChildProcess] | None = None,
        probe: Callable[[], Health] | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        startup_timeout: float = 30.0,
        poll_interval: float = 0.5,
        restart_budget: int = 5,
        restart_window: float = 60.0,
        restart_base: float = 1.0,
        restart_cap: float = 30.0,
    ) -> None:
        self.instance = instance
        self.host = host
        self.port = port
        self._vault_root = vault_root
        self._child_command = list(child_command) if child_command is not None else None
        self._log_path = log_path
        self._spawn_override = spawn
        self._probe_override = probe
        self._sleep = sleep
        self._clock = clock
        self.startup_timeout = startup_timeout
        self.poll_interval = poll_interval
        self.restart_budget = restart_budget
        self.restart_window = restart_window
        self.restart_base = restart_base
        self.restart_cap = restart_cap

        self.state = DaemonState.idle
        self.reason: str | None = None
        self.version: str | None = None
        self._proc: _ChildProcess | None = None
        self._layout_cache: VaultLayout | None = layout
        self._restart_times: list[float] = []  # clock-times of recent auto-respawns (rolling window)
        self._backoff_until: float = 0.0  # earliest clock-time the next auto-respawn may fire

    @property
    def vault_root(self) -> Path | None:
        """The vault this supervisor serves (pinned via ``--vault``), or None for cwd."""
        return self._vault_root

    # -- lifecycle ---------------------------------------------------------

    def start(self) -> DaemonState:
        """Spawn the child and poll until it is `up`, or settle `down` on failure.

        A spawn failure, an early child exit (e.g. another owner already holds the
        lock), or a startup timeout all resolve to `down` with a human reason — the
        supervisor never raises out of `start`.
        """
        # Never spawn over a live child, whatever its state says: it could only lose the lock.
        if self.state in (DaemonState.up, DaemonState.starting) or (self._proc is not None and self._proc.poll() is None):
            return self.state
        self.state = DaemonState.starting
        self.reason = None
        try:
            proc = (self._spawn_override or self._default_spawn)()
        except Exception as exc:  # noqa: BLE001 — any spawn failure is a clean `down`, never a raise
            return self._settle_down(f"spawn failed: {exc}")
        self._proc = proc

        deadline = self._clock() + self.startup_timeout
        while self._clock() < deadline:
            code = proc.poll()
            if code is not None:
                self._apply(self._classify_exit(code))  # `down` or (terminal) `conflict`
                return self.state
            health = self._probe()
            if health.status == "up":
                self.version = health.version
                self.reason = None
                self.state = DaemonState.up
                return self.state
            if health.status == "skewed":
                self.version = health.version
                self.reason = health.reason
                self.state = DaemonState.skewed
                return self.state
            self._sleep(self.poll_interval)

        proc.terminate()
        return self._settle_down("startup timed out")

    def stop(self, timeout: float = 10.0) -> DaemonState:
        """Gracefully stop the child (SIGTERM), so serve's lifespan tears down in order.

        SIGTERM lets serve's ``_lifespan`` run Invariant-D teardown (services + spoke
        down, then the store handles close) before the process exits. A child that
        does not exit within ``timeout`` is escalated to SIGKILL so Quit never hangs.
        """
        proc = self._proc
        if proc is None:
            self.state = DaemonState.idle
            return self.state
        self.state = DaemonState.stopping
        proc.terminate()
        try:
            proc.wait(timeout)
        except Exception:  # noqa: BLE001 — a stuck child must not wedge Quit — escalate to SIGKILL
            proc.kill()
        self._proc = None
        self.reason = None
        self.version = None
        self.state = DaemonState.idle
        return self.state

    def restart(self) -> DaemonState:
        """Stop the current child (if any) and start a fresh one — for version skew."""
        self.stop()
        return self.start()

    def poll_once(self) -> Health:
        """One health check of a running daemon, updating `state` to match.

        Checks the child is still alive first (a dead child is `down` — or `conflict`
        when another owner holds the lock — regardless of what the socket says), then
        the loopback status probe. A skew verdict moves to `skewed` **without**
        restarting — other sessions may be attached. This is a side-effect-free health
        read (it never respawns); `supervise()` is the read-and-heal entry point.
        """
        proc = self._proc
        if proc is None:
            return self._apply(Health("down", reason="not started"))
        code = proc.poll()
        if code is not None:
            return self._apply(self._classify_exit(code))
        health = self._probe()
        if health.status == "down":
            # The process is alive: a failed probe means it is busy or stuck, not gone.
            self.state = DaemonState.unresponsive
            self.reason = health.reason
            return health
        return self._apply(health)

    def supervise(self) -> DaemonState:
        """Read health and self-heal a recoverably-dead child (the menu-bar timer step).

        On a child that exited for a recoverable reason (crash, kill, startup timeout)
        this respawns it under capped exponential backoff and a rolling restart budget;
        exhausting the budget settles `down` with a legible reason rather than storming.
        A healthy `up` forgives the past (resets budget + backoff). The terminal states
        `conflict` (a lock a respawn cannot win) and `skewed` (others may be attached)
        are never auto-restarted — they wait for a human. `idle`/`stopping` are not this
        loop's concern.
        """
        if self.state in (DaemonState.conflict, DaemonState.skewed, DaemonState.stopping, DaemonState.idle):
            return self.state
        health = self.poll_once()
        if health.status == "up":
            self._restart_times.clear()
            self._backoff_until = 0.0
            return self.state
        if self.state in (DaemonState.conflict, DaemonState.skewed, DaemonState.unresponsive):
            return self.state  # a fresh terminal verdict, or a live child — never respawn
        now = self._clock()
        if now < self._backoff_until:
            return self.state  # still cooling off between respawns
        self._restart_times = [t for t in self._restart_times if now - t < self.restart_window]
        if len(self._restart_times) >= self.restart_budget:
            return self._settle_down(f"restart budget exhausted: {len(self._restart_times)} in {self.restart_window:g}s")
        self._restart_times.append(now)
        self._backoff_until = now + min(self.restart_base * 2.0 ** (len(self._restart_times) - 1), self.restart_cap)
        self.start()  # respawn; records its own up/down/conflict
        return self.state

    # -- client recipe (what the menu's Copy actions read) ------------------

    def token(self) -> str:
        """This instance's stable agent token — the menu-bar "Copy token" action."""
        from a2kay.transport.server_token import resolve_server_token  # noqa: PLC0415

        return resolve_server_token(self._layout())

    def attach_snippet(self) -> str:
        """The paste-ready `.mcp.json` snippet targeting this daemon (Copy snippet)."""
        from a2kay.owner.attach_recipe import mcp_json_snippet  # noqa: PLC0415

        return mcp_json_snippet(instance=self.instance, host=self.host, port=self.port, layout=self._layout())

    def log_path(self) -> Path | None:
        """Where the child's stdout/stderr is tailed (the menu's "Open logs"), if known."""
        return self._log_path

    # -- helpers -----------------------------------------------------------

    def _apply(self, health: Health) -> Health:
        self.state = {
            "up": DaemonState.up,
            "skewed": DaemonState.skewed,
            "conflict": DaemonState.conflict,
        }.get(health.status, DaemonState.down)
        self.version = health.version if health.version is not None else self.version
        self.reason = health.reason
        return health

    def _settle_down(self, reason: str) -> DaemonState:
        self.reason = reason
        self.state = DaemonState.down
        return self.state

    def _probe(self) -> Health:
        return (self._probe_override or self._default_probe)()

    def _classify_exit(self, code: int | None) -> Health:
        """Classify an early child exit from its log tail into a `Health` verdict.

        An owner-conflict (another live process holds the single-writer lock) is a
        **terminal** `conflict` — a respawn could never win it. Anything else is a
        recoverable `down` the supervision loop may retry.
        """
        tail = ""
        if self._log_path is not None and self._log_path.exists():
            tail = self._log_path.read_text(encoding="utf-8", errors="replace")[-_LOG_TAIL_BYTES:]
        low = tail.lower()
        if "ownerconflict" in low.replace("_", "") or "already owns" in low:
            return Health("conflict", reason="another owner already holds this vault")
        last = next((ln for ln in reversed(tail.splitlines()) if ln.strip()), "")
        return Health("down", reason=f"daemon exited (code {code})" + (f": {last}" if last else ""))

    # -- real (non-injected) effects --------------------------------------

    def history_alerts(self) -> tuple[str, ...]:
        """What the running server last reported history needs from a human (read from the
        machine-local status file serve writes; empty when there is none)."""
        from a2kay.services.history_sync import read_status  # noqa: PLC0415 — lazy, like the layout

        return read_status(self._layout().history_status_path).alerts

    def sync_now(self) -> None:
        """Have the running server sync with the remote now ("Sync now"): `admin sync` through
        its CLI endpoint (cli-through-the-server). The result reaches the menu through the
        status file, like every sync's."""
        import asyncio  # noqa: PLC0415 — lazy, like the layout

        from a2kay.cli.through_server import call_server  # noqa: PLC0415

        asyncio.run(call_server(self._layout(), "admin_sync", {}))

    def _layout(self) -> VaultLayout:
        if self._layout_cache is None:
            from a2kay.core.layout import VaultLayout  # noqa: PLC0415 — lazy: avoid layout IO in unit tests

            self._layout_cache = VaultLayout.resolve(self.instance, self._vault_root or Path.cwd())
        return self._layout_cache

    def default_child_command(self) -> list[str]:
        """`a2kay serve --transport http` under the current interpreter, on this port.

        Pins ``--vault`` when a vault_root is set so the child serves that exact vault
        regardless of its cwd (a `.app` starts at ``/``; ``uv run --project`` moves cwd
        to the checkout) — cwd must never decide which vault is served.
        """
        if self._child_command is not None:
            return self._child_command
        cmd = [sys.executable, "-m", "a2kay", "serve", "--transport", "http", "--host", self.host, "--port", str(self.port)]
        if self._vault_root is not None:
            cmd += ["--vault", str(self._vault_root)]
        return cmd

    def _default_spawn(self) -> _ChildProcess:
        import subprocess  # noqa: PLC0415 — only the real serve path pays for it
        from datetime import datetime  # noqa: PLC0415

        if self._log_path is None:
            self._log_path = self._layout().derived_root / "daemon.log"
        self._log_path.parent.mkdir(parents=True, exist_ok=True)
        cwd = self._vault_root or Path.cwd()
        _rotate_log(self._log_path)  # each launch starts a clean log; the prior run rolls to .1/.2
        log = self._log_path.open("w", encoding="utf-8")
        stamp = datetime.now().astimezone().isoformat(timespec="seconds")
        log.write(f"=== a2kay daemon start {stamp}: vault={cwd} port={self.port} ===\n")
        log.flush()
        return subprocess.Popen(self.default_child_command(), cwd=cwd, stdout=log, stderr=subprocess.STDOUT)

    def _default_probe(self) -> Health:
        import asyncio  # noqa: PLC0415

        from a2kay.transport.endpoint import MCP_PATH, connect  # noqa: PLC0415
        from a2kay.transport.server_token import SERVER_TOKEN_HEADER, resolve_server_token  # noqa: PLC0415
        from a2kay.transport.version import ServerVersionSkewError, build_identity, check_attach_version  # noqa: PLC0415

        url = f"http://{self.host}:{self.port}{MCP_PATH}"
        token = resolve_server_token(self._layout())

        async def _probe() -> str | None:
            client = connect(url, headers={SERVER_TOKEN_HEADER: token})
            async with client:
                info = getattr(client.initialize_result, "serverInfo", None)
                return getattr(info, "version", None)

        try:
            version = asyncio.run(_probe())
        except Exception as exc:  # noqa: BLE001 — any connect/attach failure ⇒ the daemon is down
            return Health("down", reason=f"unreachable ({type(exc).__name__})")
        try:
            check_attach_version(build_identity(), version)
        except ServerVersionSkewError as exc:
            return Health("skewed", version=version, reason=str(exc))
        return Health("up", version=version)


__all__ = ["DaemonState", "Health", "OwnerDaemon"]
