"""Pure state↔UI mapping for the menu-bar shell (serve-owner-bridge §3).

The rumps `App` is a thin face; *all* of "what should the menu show for this daemon
state" lives here so it is unit-tested with no rumps/PyObjC present. The shell calls
:func:`menu_model` and copies the result onto its widgets — nothing more.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from a2kay.core.ports import DEFAULT_PORT
from a2kay.owner.daemon import DaemonState
from a2kay.services.history_sync import alert_text

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.owner.clients import ClientStatus

_SKEW_LINE = "Code changed since start — Restart to load"

# The menu-bar title glyph per state — a glance tells you the daemon's health.
_GLYPHS = {
    DaemonState.idle: "○",
    DaemonState.starting: "◐",
    DaemonState.up: "●",
    DaemonState.unresponsive: "⊘",  # not ◍: that one read as the filled up glyph at menu-bar size (a2kay-a0ga)
    DaemonState.down: "⚠",
    DaemonState.skewed: "⇡",
    DaemonState.conflict: "⛔",
    DaemonState.stopping: "◌",
}

# Restart is offered only from a settled state, never mid-transition. `starting` counts: a stage
# can last many minutes (a model pull on a slow link), and a stuck one is restarted by hand. `conflict` is
# restartable by hand (once the other owner is gone) even though the auto-loop won't.
_RESTARTABLE = frozenset(
    {DaemonState.starting, DaemonState.up, DaemonState.unresponsive, DaemonState.down, DaemonState.skewed, DaemonState.conflict}
)


@dataclass(frozen=True)
class MenuModel:
    """What the menu-bar shell renders for one daemon snapshot."""

    title: str  # the menu-bar glyph
    status_line: str  # the disabled info row (instance · state · version · port)
    restart_enabled: bool
    history_line: str | None = None  # what history needs from a human, when anything
    sync_enabled: bool = False  # "Sync now" asks the running server, so only while it is up
    skew_line: str | None = None  # only while the server runs older code than is installed
    vault_line: str = "Vault: —"
    inbox_line: str = "Inbox: off"
    client_lines: tuple[str, ...] = ()
    ui_enabled: bool = False  # "Open UI" needs the server answering: the UI is served by the same process


def menu_model(
    state: DaemonState,
    *,
    instance: str = "default",
    port: int = DEFAULT_PORT,
    version: str | None = None,
    reason: str | None = None,
    history_alerts: tuple[str, ...] = (),
    vault: Path | None = None,
    storage: str = "git",
    inbox: Path | None = None,
    home: Path | None = None,
    clients: tuple[ClientStatus, ...] = (),
) -> MenuModel:
    """Map a daemon snapshot to the shell's icon, info row, and Restart availability.

    The info row reads ``instance · state · version · :port``; a `down`/`conflict` state
    appends its human reason so the failure is legible from the menu, and `starting` the stage
    the server waits for. A `skewed` state gets
    its own line instead. Below it: the vault, the inbox, and one line per client.
    """
    line = " · ".join((instance, str(state), version or "—", f":{port}"))
    if reason and state in (DaemonState.down, DaemonState.conflict):
        line += f" — {reason}"
    if state is DaemonState.conflict:
        line += " — quit it, then Restart"
    if reason and state is DaemonState.starting:
        line += f" — {reason}"
    if state is DaemonState.unresponsive:
        line += " — not answering" + (f": {reason}" if reason else "")
    # The daemon glyph is not changed by any alert: the server is up, history needs a hand.
    history = "; ".join(alert_text(alert) for alert in history_alerts) or None
    return MenuModel(
        title=_GLYPHS.get(state, "?"),
        status_line=line,
        restart_enabled=state in _RESTARTABLE,
        history_line=history,
        sync_enabled=state is DaemonState.up,
        ui_enabled=state is DaemonState.up,
        skew_line=_SKEW_LINE if state is DaemonState.skewed else None,
        vault_line=f"Vault: {_shown(vault, home)} · {storage}" if vault is not None else "Vault: —",
        inbox_line=f"Inbox: {_shown(inbox, home)}" if inbox is not None else "Inbox: off",
        client_lines=tuple(f"{c.name} {c.state}" for c in clients),
    )


def _shown(path: Path | None, home: Path | None) -> str:
    """``path`` with the home folder written as ``~``."""
    if path is None:
        return "—"
    if home is not None and path.is_relative_to(home):
        return f"~/{path.relative_to(home)}"
    return str(path)


__all__ = ["MenuModel", "menu_model"]
