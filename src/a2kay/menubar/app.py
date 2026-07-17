"""macOS menu-bar shell over the owner-daemon supervisor (serve-owner-bridge §3).

A thin `rumps.App`: it owns an :class:`~a2kay.owner_daemon.OwnerDaemon`, maps the
daemon's state to the menu-bar icon via :func:`~a2kay.menubar.state_view.menu_model`,
and routes menu clicks to supervisor calls. No lifecycle or recipe logic lives here —
that is the supervisor's job (and its tests). rumps/PyObjC is a **desktop-only extra**
(`pip install 'a2kay[desktop]'`); nothing in the serve spine imports this module, so
`a2kay serve` runs with no GUI toolkit present.

Run it with ``python -m a2kay.menubar.app`` (or the packaged `.app`, Task 4).
"""

from __future__ import annotations

import subprocess

import rumps  # ty: ignore[unresolved-import]

from a2kay.menubar.state_view import menu_model
from a2kay.owner_daemon import OwnerDaemon


def _pbcopy(text: str) -> None:
    """Put ``text`` on the macOS clipboard (the menu's Copy actions)."""
    subprocess.run(["pbcopy"], input=text.encode(), check=False)


class MenuBarApp(rumps.App):
    """The status-bar face: daemon state → icon, menu clicks → supervisor calls."""

    def __init__(self, daemon: OwnerDaemon | None = None) -> None:
        super().__init__("a2kay", quit_button=None)
        self._daemon = daemon or OwnerDaemon()
        self._info = rumps.MenuItem("starting…")
        self._restart = rumps.MenuItem("Restart", callback=self._on_restart)
        self.menu = [
            self._info,
            None,
            rumps.MenuItem("Copy .mcp.json snippet", callback=self._on_copy_snippet),
            rumps.MenuItem("Copy token", callback=self._on_copy_token),
            rumps.MenuItem("Open logs", callback=self._on_open_logs),
            self._restart,
            None,
            rumps.MenuItem("Quit a2kay", callback=self._on_quit),
        ]
        self._daemon.start()
        self._refresh()

    @rumps.timer(3)
    def _tick(self, _sender: object) -> None:
        """Poll the daemon every few seconds and repaint the menu from its state."""
        self._daemon.poll_once()
        self._refresh()

    def _refresh(self) -> None:
        """Copy the current :func:`menu_model` onto the widgets — the only UI logic."""
        model = menu_model(
            self._daemon.state,
            instance=self._daemon.instance,
            port=self._daemon.port,
            version=self._daemon.version,
            reason=self._daemon.reason,
        )
        self.title = model.title
        self._info.title = model.status_line
        self._restart.set_callback(self._on_restart if model.restart_enabled else None)

    # -- menu actions: pure delegation to the supervisor --------------------

    def _on_restart(self, _sender: object) -> None:
        self._daemon.restart()
        self._refresh()

    def _on_copy_snippet(self, _sender: object) -> None:
        _pbcopy(self._daemon.attach_snippet())

    def _on_copy_token(self, _sender: object) -> None:
        _pbcopy(self._daemon.token())

    def _on_open_logs(self, _sender: object) -> None:
        log = self._daemon.log_path()
        if log is not None:
            subprocess.run(["open", str(log)], check=False)

    def _on_quit(self, _sender: object) -> None:
        self._daemon.stop()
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
    MenuBarApp(daemon).run()


if __name__ == "__main__":
    main()
