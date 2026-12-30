from __future__ import annotations

import asyncio
import json
import sys
import time
import urllib.error
import urllib.request
from enum import StrEnum
from typing import TYPE_CHECKING

from any_proc.supervise import Child, Health, State, Supervisor, rotate_log
from mcp.types import TextContent

from a2kay.core.ports import DEFAULT_PORT
from a2kay.core.vault.owner_lock import OWNER_CONFLICT_PHRASE
from a2kay.owner.log_rotation import trim_in_place
from a2kay.owner.log_view import recent_log
from a2kay.transport.cli_endpoint import call_server
from a2kay.wire.models.intro import IntroResult

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout
    from a2kay.wire.models.intro import JobWarning

_LOG_TAIL_BYTES = 4096
LOG_MAX_BYTES = 5_000_000
LOG_KEEP = 2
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
    unresponsive = "unresponsive"
    down = "down"
    skewed = "skewed"
    conflict = "conflict"
    stopping = "stopping"


class OwnerDaemon:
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
        probe_timeout: float = PROBE_TIMEOUT_SECONDS,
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
        self._probe_timeout = probe_timeout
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
        return f"http://{self.host}:{self.port}/ui/"

    @property
    def vault_root(self) -> Path | None:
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

    def start(self) -> DaemonState:
        self._sup.start()
        return self.state

    def stop(self, timeout: float = 10.0) -> DaemonState:
        self._sup.stop(timeout)
        return self.state

    def restart(self) -> DaemonState:
        self._sup.restart()
        return self.state

    def poll_once(self) -> Health:
        return self._sup.poll_once()

    def supervise(self) -> DaemonState:
        self._trim_logs()
        self._sup.supervise()
        return self.state

    def _trim_logs(self) -> None:
        if self._log_path is None:
            return
        for log in (self._crash_path(self._log_path), self._log_path.with_name("login-item.log")):
            trim_in_place(log, max_bytes=LOG_MAX_BYTES, keep=LOG_KEEP)

    def attach_snippet(self) -> str:
        from a2kay.owner.attach_recipe import mcp_json_snippet  # noqa: PLC0415

        return mcp_json_snippet(instance=self.instance, host=self.host, port=self.port)

    def log_path(self) -> Path | None:
        return self._log_path

    def recent_log(self) -> Path | None:
        return None if self._log_path is None else recent_log(self._log_path)

    @staticmethod
    def _crash_path(log: Path) -> Path:
        return log.with_name("daemon.crash.log")

    def _classify_exit(self, code: int) -> Health:
        tail = self._recent_tail()
        if OWNER_CONFLICT_PHRASE in tail:
            return Health("conflict", reason="another owner already holds this vault")
        last = next((ln for ln in reversed(tail.splitlines()) if ln.strip()), "")
        return Health("down", reason=f"daemon exited (code {code})" + (f": {last}" if last else ""))

    def _recent_tail(self) -> str:
        if self._log_path is None:
            return ""
        files = sorted((f for f in (self._log_path, self._crash_path(self._log_path)) if f.exists()), key=lambda f: f.stat().st_mtime)
        return "".join(f.read_text(encoding="utf-8", errors="replace")[-_LOG_TAIL_BYTES:] for f in files)

    def history_alerts(self) -> tuple[str, ...]:
        from a2kay.services.history.sync import read_status_for_surface  # noqa: PLC0415

        return read_status_for_surface(self._layout().history_status_path).alerts

    @property
    def warning_state_path(self) -> Path:
        return self._layout().derived_root / "menubar-warnings.json"

    def job_warnings(self) -> list[JobWarning]:
        result = asyncio.run(call_server(self._layout(), "meta_intro", {"view": "stats"}, wait=0))
        if result.is_error or not result.content or not isinstance(result.content[0], TextContent):
            msg = "could not read job warnings from the daemon"
            raise ValueError(msg)
        return IntroResult.model_validate_json(result.content[0].text).warnings

    def sync_now(self) -> None:
        import asyncio  # noqa: PLC0415

        from a2kay.transport.cli_endpoint import call_server  # noqa: PLC0415

        asyncio.run(call_server(self._layout(), "admin_sync", {}))

    def _layout(self) -> VaultLayout:
        if self._layout_cache is None:
            from a2kay.core.vault.layout import VaultLayout  # noqa: PLC0415

            self._layout_cache = VaultLayout.resolve(self.instance, self._vault_root)
        return self._layout_cache

    def default_child_command(self) -> list[str]:
        if self._child_command is not None:
            return self._child_command
        cmd = [sys.executable, "-m", "a2kay", "serve", "--transport", "http", "--host", self.host, "--port", str(self.port)]
        if self._vault_root is not None:
            cmd += ["--vault", str(self._vault_root)]
        if self._log_path is not None:
            cmd += ["--log-file", str(self._log_path)]
        return cmd

    def _default_spawn(self) -> Child:
        import subprocess  # noqa: PLC0415
        from datetime import datetime  # noqa: PLC0415

        if self._log_path is None:
            self._log_path = self._layout().derived_root / "daemon.log"
        self._log_path.parent.mkdir(parents=True, exist_ok=True)
        cwd = self._layout().vault_root
        crash_path = self._crash_path(self._log_path)
        if crash_path.exists() and crash_path.stat().st_size >= LOG_MAX_BYTES:
            rotate_log(crash_path, keep=LOG_KEEP)
        crash = crash_path.open("a", encoding="utf-8")
        stamp = datetime.now().astimezone().isoformat(timespec="seconds")
        crash.write(f"=== a2kay daemon start {stamp}: vault={cwd} port={self.port} ===\n")
        crash.flush()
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
            version = asyncio.run(asyncio.wait_for(_probe(), self._probe_timeout))
        except Exception as exc:  # noqa: BLE001
            body = self._healthz()
            return stage_health(body) if body is not None else Health("down", reason=f"unreachable ({type(exc).__name__})")
        try:
            check_attach_version(build_identity(), version)
        except ServerVersionSkewError as exc:
            return Health("skewed", version=version, reason=str(exc))
        return Health("up", version=version)

    def _healthz(self) -> Mapping[str, object] | None:
        url = f"http://{self.host}:{self.port}/healthz"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(url, timeout=2.0) as reply:
                raw: bytes = reply.read()
        except urllib.error.HTTPError as exc:
            raw = exc.read()
        except OSError:
            return None
        try:
            body: object = json.loads(raw)
        except ValueError:
            return None
        return body if isinstance(body, dict) else None


def stage_health(body: Mapping[str, object]) -> Health:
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
