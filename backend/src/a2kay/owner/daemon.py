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

import json
import sys
import time
import urllib.error
import urllib.request
from enum import StrEnum
from typing import TYPE_CHECKING

from any_proc.supervise import Child, Health, State, Supervisor, rotate_log

from a2kay.core.ports import DEFAULT_PORT
from a2kay.core.vault.owner_lock import OWNER_CONFLICT_PHRASE
from a2kay.owner.log_rotation import trim_in_place
from a2kay.owner.log_view import recent_log

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout

# How much of the child's log tail to scan when explaining an early exit.
_LOG_TAIL_BYTES = 4096
#: The logs the tray itself holds open (daemon.crash.log, login-item.log) roll once they hold this much (5 MB), at the next
#: start or on a supervisor tick: three files in all each. daemon.log is the server's own and rolls daily (transport/stage_log.py).
LOG_MAX_BYTES = 5_000_000
LOG_KEEP = 2
#: How long one probe may wait for the server's MCP answer. A hung server (its loop blocked) still accepts the connection
#: and says nothing; the client's own wait was 33 s, so the menu changed 30 s late (a2kay-a0ga).
PROBE_TIMEOUT_SECONDS = 5.0


class DaemonState(StrEnum):
    """The supervised daemon's lifecycle state (the icon reflects this).

    The supervisor's states, with its one ``terminal`` state split by the verdict's name:
    ``skewed`` (the probe saw another version; others may be attached) and ``conflict``
    (the child exited because another owner holds the vault).
    """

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


class OwnerDaemon:
    """Supervises one `a2kay serve --transport http` child for an instance.

    The lifecycle is :class:`any_proc.supervise.Supervisor`; this adds what is a2kay's: the
    serve command and its log, the version probe, the owner-conflict reading of an exit,
    and the menu's snippet, history alerts and sync request. ``spawn`` and ``probe``
    are injectable (default the real ``subprocess.Popen`` and loopback status probe), as
    are ``sleep``/``clock`` for the startup poll loop.
    """

    def __init__(
        self,
        *,
        instance: str = "default",
        host: str = "127.0.0.1",
        port: int = DEFAULT_PORT,
        vault_root: Path | None = None,
        layout: VaultLayout | None = None,
        child_command: Sequence[str] | None = None,
        log_path: Path | None = None,
        spawn: Callable[[], Child] | None = None,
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
        self._layout_cache: VaultLayout | None = layout
        self._sup = Supervisor(
            spawn or self._default_spawn,
            probe or self._default_probe,
            classify_exit=self._classify_exit,
            sleep=sleep,
            clock=clock,
            startup_timeout=startup_timeout,
            poll_interval=poll_interval,
            restart_budget=restart_budget,
            restart_window=restart_window,
            restart_base=restart_base,
            restart_cap=restart_cap,
        )

    def ui_url(self) -> str:
        """Where the owner's web UI is: the server's own address and port (ADR 0078), no second listener."""
        return f"http://{self.host}:{self.port}/ui/"

    @property
    def vault_root(self) -> Path | None:
        """The vault this supervisor serves (pinned via ``--vault``), or None for cwd."""
        return self._vault_root

    @property
    def state(self) -> DaemonState:
        if self._sup.state is State.terminal:
            return DaemonState(self._sup.terminal)
        return DaemonState(self._sup.state.value)

    @property
    def reason(self) -> str | None:
        return self._sup.reason

    @property
    def version(self) -> str | None:
        return self._sup.version

    # -- lifecycle ---------------------------------------------------------

    def start(self) -> DaemonState:
        """Spawn the child and poll until it is `up`, or settle `down` (or `conflict`); never raises."""
        self._sup.start()
        return self.state

    def stop(self, timeout: float = 10.0) -> DaemonState:
        """SIGTERM the child so serve's lifespan runs Invariant-D teardown; SIGKILL after ``timeout``."""
        self._sup.stop(timeout)
        return self.state

    def restart(self) -> DaemonState:
        """Stop the current child (if any) and start a fresh one — for version skew."""
        self._sup.restart()
        return self.state

    def poll_once(self) -> Health:
        """One health check of a running daemon, updating `state`; never respawns."""
        return self._sup.poll_once()

    def supervise(self) -> DaemonState:
        """Read health and respawn a recoverably dead child (the menu-bar timer step).

        `conflict` and `skewed` are never auto-restarted; they wait for a human.
        """
        self._trim_logs()
        self._sup.supervise()
        return self.state

    def _trim_logs(self) -> None:
        """Roll the crash log and the tray's login-item.log in place once over the cap: the tray holds both open."""
        if self._log_path is None:
            return
        for log in (self._crash_path(self._log_path), self._log_path.with_name("login-item.log")):
            trim_in_place(log, max_bytes=LOG_MAX_BYTES, keep=LOG_KEEP)

    # -- client recipe (what the menu's Copy actions read) ------------------

    def attach_snippet(self) -> str:
        """The paste-ready `.mcp.json` snippet targeting this daemon (Copy snippet)."""
        from a2kay.owner.attach_recipe import mcp_json_snippet  # noqa: PLC0415

        return mcp_json_snippet(instance=self.instance, host=self.host, port=self.port)

    def log_path(self) -> Path | None:
        """The server's own log, which it writes and rolls daily itself, if known."""
        return self._log_path

    def recent_log(self) -> Path | None:
        """The file the menu's "Open logs" opens: the last few days of the log, built fresh (None when no log is known)."""
        return None if self._log_path is None else recent_log(self._log_path)

    @staticmethod
    def _crash_path(log: Path) -> Path:
        """What the child's stderr (a traceback, a native library's message) is written to: the tray's file, never the server's."""
        return log.with_name("daemon.crash.log")

    # -- helpers -----------------------------------------------------------

    def _classify_exit(self, code: int) -> Health:
        """Classify an early child exit from its log tail into a `Health` verdict.

        An owner-conflict (another live process holds the single-writer lock; serve prints
        the lock's refusal, which carries `OWNER_CONFLICT_PHRASE`) is a **terminal**
        `conflict` — a respawn could never win it. Anything else is a recoverable `down`
        the supervision loop may retry.
        """
        tail = self._recent_tail()
        if OWNER_CONFLICT_PHRASE in tail:
            return Health("conflict", reason="another owner already holds this vault")
        last = next((ln for ln in reversed(tail.splitlines()) if ln.strip()), "")
        return Health("down", reason=f"daemon exited (code {code})" + (f": {last}" if last else ""))

    def _recent_tail(self) -> str:
        """The end of the server's log and of its crash log, the one written to last at the end."""
        if self._log_path is None:
            return ""
        files = sorted((f for f in (self._log_path, self._crash_path(self._log_path)) if f.exists()), key=lambda f: f.stat().st_mtime)
        return "".join(f.read_text(encoding="utf-8", errors="replace")[-_LOG_TAIL_BYTES:] for f in files)

    # -- real (non-injected) effects --------------------------------------

    def history_alerts(self) -> tuple[str, ...]:
        """What the running server last reported history needs from a human (read from the
        machine-local status file serve writes; empty when there is none)."""
        from a2kay.services.history.sync import read_status_for_surface  # noqa: PLC0415 — lazy, like the layout

        return read_status_for_surface(self._layout().history_status_path).alerts

    def sync_now(self) -> None:
        """Have the running server sync with the remote now ("Sync now"): `admin sync` through
        its CLI endpoint (cli-through-the-server). The result reaches the menu through the
        status file, like every sync's."""
        import asyncio  # noqa: PLC0415 — lazy, like the layout

        from a2kay.transport.cli_endpoint import call_server  # noqa: PLC0415

        asyncio.run(call_server(self._layout(), "admin_sync", {}))

    def _layout(self) -> VaultLayout:
        if self._layout_cache is None:
            from a2kay.core.vault.layout import VaultLayout  # noqa: PLC0415 — lazy: avoid layout IO in unit tests

            self._layout_cache = VaultLayout.resolve(self.instance, self._vault_root)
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
        if self._log_path is not None:
            cmd += ["--log-file", str(self._log_path)]  # the server writes and rolls its own log
        return cmd

    def _default_spawn(self) -> Child:
        import subprocess  # noqa: PLC0415 — only the real serve path pays for it
        from datetime import datetime  # noqa: PLC0415

        if self._log_path is None:
            self._log_path = self._layout().derived_root / "daemon.log"
        self._log_path.parent.mkdir(parents=True, exist_ok=True)
        cwd = self._layout().vault_root
        crash_path = self._crash_path(self._log_path)
        if crash_path.exists() and crash_path.stat().st_size >= LOG_MAX_BYTES:
            rotate_log(crash_path, keep=LOG_KEEP)  # over the cap: .crash.log -> .1 -> .2, the oldest dropped
        crash = crash_path.open("a", encoding="utf-8")  # a restart never erases the run before it (a2kay-v80b)
        stamp = datetime.now().astimezone().isoformat(timespec="seconds")
        crash.write(f"=== a2kay daemon start {stamp}: vault={cwd} port={self.port} ===\n")
        crash.flush()
        # stdout goes nowhere: the server's logger writes daemon.log itself, so a copy here would grow without bound.
        # The child holds its own copy of the crash log; this one closes once it is started (no descriptor kept per restart).
        with crash:
            return subprocess.Popen(self.default_child_command(), cwd=cwd, stdout=subprocess.DEVNULL, stderr=crash)

    def _default_probe(self) -> Health:
        import asyncio  # noqa: PLC0415

        from a2kay.transport.endpoint import MCP_PATH, connect  # noqa: PLC0415
        from a2kay.transport.version import ServerVersionSkewError, build_identity, check_attach_version  # noqa: PLC0415

        url = f"http://{self.host}:{self.port}{MCP_PATH}"

        async def _probe() -> str | None:
            client = connect(url)
            async with client:
                info = getattr(client.initialize_result, "serverInfo", None)
                return getattr(info, "version", None)

        try:
            version = asyncio.run(asyncio.wait_for(_probe(), PROBE_TIMEOUT_SECONDS))
        except Exception as exc:  # noqa: BLE001 — any connect/attach failure ⇒ ask /healthz what it waits for
            body = self._healthz()
            return stage_health(body) if body is not None else Health("down", reason=f"unreachable ({type(exc).__name__})")
        try:
            check_attach_version(build_identity(), version)
        except ServerVersionSkewError as exc:
            return Health("skewed", version=version, reason=str(exc))
        return Health("up", version=version)

    def _healthz(self) -> Mapping[str, object] | None:
        """The child's ``/healthz`` body, or None when nothing answers it."""
        url = f"http://{self.host}:{self.port}/healthz"
        # No proxy: the child listens on this host.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(url, timeout=2.0) as reply:
                raw: bytes = reply.read()
        except urllib.error.HTTPError as exc:
            raw = exc.read()  # 503: the server answers, and waits for the stage it names
        except OSError:
            return None
        try:
            body: object = json.loads(raw)
        except ValueError:
            return None
        return body if isinstance(body, dict) else None


def stage_health(body: Mapping[str, object]) -> Health:
    """The verdict a ``/healthz`` body gives while the agent surface does not answer (a2kay-k2pq).

    A server pulling its models, cloning or recovering answers ``/healthz`` and nothing else:
    it is ``starting``, named by its stage and progress, and the supervisor waits for it
    however long the stage takes. A refused start is ``down`` (the child is about to exit).
    """
    version = body.get("version")
    version = version if isinstance(version, str) else None
    stage, message = body.get("stage"), body.get("message")
    if not isinstance(stage, str):
        return Health("down", version=version, reason="/healthz answered without a stage")
    if stage == "ready":
        return Health("down", version=version, reason="ready on /healthz but the agent surface does not answer")
    reason = f"{stage}: {message}" if isinstance(message, str) and message else stage
    progress = body.get("progress")
    if isinstance(progress, dict):
        done, total = progress.get("done"), progress.get("total")
        if isinstance(done, int) and isinstance(total, int) and total > 0:
            reason += f" ({done * 100 // total}%)"
    return Health("down" if stage == "refused" else "starting", version=version, reason=reason)


__all__ = ["DaemonState", "Health", "OwnerDaemon", "stage_health"]
