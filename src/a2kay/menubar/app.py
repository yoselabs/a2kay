"""macOS menu-bar shell over the owner-daemon supervisor (serve-owner-bridge §3).

A thin `rumps.App`: it owns an :class:`~a2kay.owner.daemon.OwnerDaemon`, maps the
daemon's state to the menu-bar icon via :func:`~a2kay.menubar.state_view.menu_model`,
and routes menu clicks to supervisor calls. No lifecycle or recipe logic lives here —
that is the supervisor's job (and its tests). rumps/PyObjC is a **desktop-only extra**
(`pip install 'a2kay[desktop]'`); nothing in the serve spine imports this module, so
`a2kay serve` runs with no GUI toolkit present.

Run it with ``python -m a2kay.menubar.app`` (or the packaged `.app`, Task 4).
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import rumps

from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.vault_config import read_vault_config
from a2kay.menubar.dock import hide_dock_icon
from a2kay.menubar.state_view import menu_model
from a2kay.menubar.worker import Worker
from a2kay.owner import login_item as owner_login_item
from a2kay.owner.clients import client_statuses
from a2kay.owner.daemon import OwnerDaemon


def _pbcopy(text: str) -> None:
    """Put ``text`` on the macOS clipboard (the menu's Copy actions)."""
    subprocess.run(["pbcopy"], input=text.encode(), check=False)


def _launchagents_dir() -> Path:
    return Path.home() / "Library" / "LaunchAgents"


def _launchctl(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def _show(item: rumps.MenuItem, line: str | None) -> None:
    """A line that exists only sometimes: hidden when there is nothing to say."""
    item.title = line or ""
    if line is None:
        item.hide()
    else:
        item.show()


def _inbox_dir() -> Path | None:
    """The inbox folder this process runs with, so toggling start-at-login keeps it."""
    folder = os.environ.get("A2KAY_INBOX_DIR")
    return Path(folder) if folder else None


def _storage_mode(vault: Path | None) -> str:
    """How the vault keeps its history, for the menu line; a vault whose config cannot be read shows the default."""
    if vault is None:
        return "git"
    try:
        return read_vault_config(vault).storage
    except InvalidArgumentError:
        return "git"


class MenuBarApp(rumps.App):
    """The status-bar face: daemon state → icon, menu clicks → supervisor calls."""

    def __init__(self, daemon: OwnerDaemon | None = None) -> None:
        super().__init__("a2kay", quit_button=None)
        self._daemon = daemon or OwnerDaemon()
        self._info = rumps.MenuItem("starting…")
        self._skew = rumps.MenuItem("")
        self._history = rumps.MenuItem("")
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
            rumps.MenuItem("Copy token", callback=self._on_copy_token),
            rumps.MenuItem("Open logs", callback=self._on_open_logs),
            self._sync,
            self._restart,
            self._login_item,
            None,
            rumps.MenuItem("Quit a2kay", callback=self._on_quit),
        ]
        # Starting blocks until the child is up (minutes on a cold index): off the main
        # thread, or the menu has no icon and no Quit until it returns.
        self._worker = Worker()
        self._worker.submit(self._daemon.start)
        self._refresh()

    @rumps.timer(3)
    def _tick(self, _sender: object) -> None:
        """Supervise the daemon every few seconds and repaint the menu from its state.

        ``supervise()`` (not a bare poll) so a crashed child is auto-respawned
        backoff-capped; owner-conflict/skew stay terminal and wait for a human. It runs
        on the worker; while a start or restart is still running, this tick only paints.
        """
        self._worker.submit(self._daemon.supervise)
        self._refresh()

    def _refresh(self) -> None:
        """Copy the current :func:`menu_model` onto the widgets — the only UI logic."""
        model = menu_model(
            self._daemon.state,
            instance=self._daemon.instance,
            port=self._daemon.port,
            version=self._daemon.version,
            reason=self._daemon.reason,
            history_alerts=self._daemon.history_alerts(),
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

    # -- menu actions: pure delegation to the supervisor --------------------

    def _on_restart(self, _sender: object) -> None:
        self._worker.submit(self._daemon.restart)
        self._refresh()

    def _on_sync(self, _sender: object) -> None:
        self._worker.submit(self._daemon.sync_now)

    def _on_toggle_login_item(self, _sender: object) -> None:
        """Install/remove the LaunchAgent so the owner (re)starts at login + on death."""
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
                # launchd refused. Say so — the menu item would otherwise flip back to
                # "Start at login" with no explanation.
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

    def _on_copy_token(self, _sender: object) -> None:
        _pbcopy(self._daemon.token())

    def _on_open_logs(self, _sender: object) -> None:
        log = self._daemon.log_path()
        if log is not None:
            subprocess.run(["open", str(log)], check=False)

    def _on_quit(self, _sender: object) -> None:
        # Stopping the child ends a start still polling it; then no worker thread is
        # mid-call when the interpreter shuts down.
        self._daemon.stop()
        self._worker.close(timeout=15.0)
        rumps.quit_application()


def main() -> None:
    """Launch the menu-bar app (desktop entry point).

    A macOS `.app` launches with cwd `/`, so the vault it should serve is read from
    ``A2KAY_VAULT`` (the packaged launcher bakes it). Falls back to cwd when unset,
    for running from a vault directory during development.
    """
    import os  # noqa: PLC0415
    from pathlib import Path  # noqa: PLC0415

    # A generous startup budget: a large vault's cold index (build_components runs
    # before uvicorn binds) can take well over the 30s default — a live, indexing
    # child must not be killed as if it were stuck.
    vault = os.environ.get("A2KAY_VAULT")
    daemon = OwnerDaemon(vault_root=Path(vault), startup_timeout=300.0) if vault else OwnerDaemon(startup_timeout=300.0)
    hide_dock_icon()
    MenuBarApp(daemon).run()


if __name__ == "__main__":
    main()
