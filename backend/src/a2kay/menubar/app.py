from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import rumps

from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.vault.vault_config import read_vault_config
from a2kay.menubar.dock import hide_dock_icon
from a2kay.menubar.state_view import menu_model
from a2kay.menubar.work_notices import WarningMonitor, notify_macos
from a2kay.menubar.worker import Worker
from a2kay.owner import login_item as owner_login_item
from a2kay.owner.clients import client_statuses
from a2kay.owner.daemon import DaemonState, OwnerDaemon

_WARNINGS_EVERY_SECONDS = 60.0


def _pbcopy(text: str) -> None:
    subprocess.run(["pbcopy"], input=text.encode(), check=False)


def _launchagents_dir() -> Path:
    return Path.home() / "Library" / "LaunchAgents"


def _launchctl(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def _show(item: rumps.MenuItem, line: str | None) -> None:
    item.title = line or ""
    if line is None:
        item.hide()
    else:
        item.show()


def _inbox_dir() -> Path | None:
    folder = os.environ.get("A2KAY_INBOX_DIR")
    return Path(folder) if folder else None


def _storage_mode(vault: Path | None) -> str:
    if vault is None:
        return "git"
    try:
        return read_vault_config(vault).storage
    except InvalidArgumentError:
        return "git"


class MenuBarApp(rumps.App):
    def __init__(self, daemon: OwnerDaemon | None = None) -> None:
        super().__init__("a2kay", quit_button=None)
        self._daemon = daemon or OwnerDaemon()
        self._info = rumps.MenuItem("starting…")
        self._skew = rumps.MenuItem("")
        self._history = rumps.MenuItem("")
        self._warnings_due = 0.0
        self._warning_monitor = WarningMonitor(self._daemon.warning_state_path, self._daemon.job_warnings, notify_macos)
        self._vault = rumps.MenuItem("Vault: —", callback=self._on_open_vault)
        self._inbox = rumps.MenuItem("Inbox: off")
        self._clients = [rumps.MenuItem("") for _ in range(3)]
        self._restart = rumps.MenuItem("Restart", callback=self._on_restart)
        self._sync = rumps.MenuItem("Sync now", callback=self._on_sync)
        self._ui = rumps.MenuItem("Open UI", callback=self._on_open_ui)
        self._login_item = rumps.MenuItem("Start at login", callback=self._on_toggle_login_item)
        self.menu = [
            self._info,
            self._skew,
            self._history,
            self._vault,
            self._inbox,
            None,
            self._ui,
            *self._clients,
            None,
            rumps.MenuItem("Copy .mcp.json snippet", callback=self._on_copy_snippet),
            rumps.MenuItem("Open logs", callback=self._on_open_logs),
            self._sync,
            self._restart,
            self._login_item,
            None,
            rumps.MenuItem("Quit a2kay", callback=self._on_quit),
        ]
        self._worker = Worker()
        self._worker.submit(self._daemon.start)
        self._refresh()

    @rumps.timer(3)
    def _tick(self, _sender: object) -> None:
        self._worker.submit(self._poll)
        self._refresh()

    def _poll(self) -> None:
        self._daemon.supervise()
        if self._daemon.state is DaemonState.up and time.monotonic() >= self._warnings_due:
            self._warnings_due = time.monotonic() + _WARNINGS_EVERY_SECONDS
            self._warning_monitor.poll()

    def _refresh(self) -> None:
        model = menu_model(
            self._daemon.state,
            instance=self._daemon.instance,
            port=self._daemon.port,
            version=self._daemon.version,
            reason=self._daemon.reason,
            history_alerts=self._daemon.history_alerts(),
            job_warnings=self._warning_monitor.lines,
            vault=self._daemon.vault_root,
            storage=_storage_mode(self._daemon.vault_root),
            inbox=_inbox_dir(),
            home=Path.home(),
            clients=client_statuses(Path.home()),
        )
        self.title = model.title
        self._info.title = model.status_line
        _show(self._skew, model.skew_line)
        _show(self._history, model.history_line)
        self._vault.title = model.vault_line
        self._inbox.title = model.inbox_line
        self._inbox.set_callback(self._on_open_inbox if _inbox_dir() is not None else None)
        for item, line in zip(self._clients, model.client_lines, strict=False):
            item.title = line
        self._restart.set_callback(self._on_restart if model.restart_enabled else None)
        self._sync.set_callback(self._on_sync if model.sync_enabled else None)
        self._ui.set_callback(self._on_open_ui if model.ui_enabled else None)
        self._login_item.state = int(self._login_item_status().loaded)

    def _login_item_status(self) -> owner_login_item.LoginItemStatus:
        return owner_login_item.status(instance=self._daemon.instance, agents_dir=_launchagents_dir(), run_launchctl=_launchctl)

    def _on_restart(self, _sender: object) -> None:
        self._worker.submit(self._daemon.restart)
        self._refresh()

    def _on_sync(self, _sender: object) -> None:
        self._worker.submit(self._daemon.sync_now)

    def _on_toggle_login_item(self, _sender: object) -> None:
        if self._login_item_status().installed:
            owner_login_item.uninstall(instance=self._daemon.instance, agents_dir=_launchagents_dir(), run_launchctl=_launchctl)
        else:
            try:
                owner_login_item.install(
                    instance=self._daemon.instance,
                    vault_root=self._daemon.vault_root or Path.cwd(),
                    agents_dir=_launchagents_dir(),
                    run_launchctl=_launchctl,
                    inbox_dir=_inbox_dir(),
                )
            except owner_login_item.LoginItemError as exc:
                rumps.alert("Start at login failed", str(exc))
        self._refresh()

    def _on_open_ui(self, _sender: object) -> None:
        subprocess.run(["open", self._daemon.ui_url()], check=False)

    def _on_open_vault(self, _sender: object) -> None:
        if self._daemon.vault_root is not None:
            subprocess.run(["open", str(self._daemon.vault_root)], check=False)

    def _on_open_inbox(self, _sender: object) -> None:
        folder = _inbox_dir()
        if folder is not None:
            subprocess.run(["open", str(folder)], check=False)

    def _on_copy_snippet(self, _sender: object) -> None:
        _pbcopy(self._daemon.attach_snippet())

    def _on_open_logs(self, _sender: object) -> None:
        log = self._daemon.recent_log()
        if log is not None:
            subprocess.run(["open", str(log)], check=False)

    def _on_quit(self, _sender: object) -> None:
        self._daemon.stop()
        self._worker.close(timeout=15.0)
        rumps.quit_application()


def main() -> None:
    import os  # noqa: PLC0415
    from pathlib import Path  # noqa: PLC0415

    vault = os.environ.get("A2KAY_VAULT")
    daemon = OwnerDaemon(vault_root=Path(vault), startup_timeout=300.0) if vault else OwnerDaemon(startup_timeout=300.0)
    hide_dock_icon()
    MenuBarApp(daemon).run()


if __name__ == "__main__":
    main()
