"""Pure state↔UI mapping for the menu-bar shell (serve-owner-bridge §3).

The rumps `App` is a thin face; *all* of "what should the menu show for this daemon
state" lives here so it is unit-tested with no rumps/PyObjC present. The shell calls
:func:`menu_model` and copies the result onto its widgets — nothing more.
"""

from __future__ import annotations

from dataclasses import dataclass

from a2kay.owner.daemon import DaemonState
from a2kay.services.history_sync import alert_text

# The menu-bar title glyph per state — a glance tells you the daemon's health.
_GLYPHS = {
    DaemonState.idle: "○",
    DaemonState.starting: "◐",
    DaemonState.up: "●",
    DaemonState.down: "⚠",
    DaemonState.skewed: "⇡",
    DaemonState.conflict: "⛔",
    DaemonState.stopping: "◌",
}

# Restart is offered only from a settled state, never mid-transition. `conflict` is
# restartable by hand (once the other owner is gone) even though the auto-loop won't.
_RESTARTABLE = frozenset({DaemonState.up, DaemonState.down, DaemonState.skewed, DaemonState.conflict})


@dataclass(frozen=True)
class MenuModel:
    """What the menu-bar shell renders for one daemon snapshot."""

    title: str  # the menu-bar glyph
    status_line: str  # the disabled info row (instance · state · version · port)
    restart_enabled: bool
    history_line: str | None = None  # what history needs from a human, when anything
    sync_enabled: bool = False  # "Sync now" asks the running server, so only while it is up


def menu_model(
    state: DaemonState,
    *,
    instance: str = "default",
    port: int = 8000,
    version: str | None = None,
    reason: str | None = None,
    history_alerts: tuple[str, ...] = (),
) -> MenuModel:
    """Map a daemon snapshot to the shell's icon, info row, and Restart availability.

    The info row reads ``instance · state · version · :port``; a `down`/`skewed`
    state appends its human reason so the failure is legible from the menu.
    """
    line = " · ".join((instance, str(state), version or "—", f":{port}"))
    if reason and state in (DaemonState.down, DaemonState.skewed, DaemonState.conflict):
        line += f" — {reason}"
    if state is DaemonState.conflict:
        line += " — quit it, then Restart"
    # The daemon glyph is not changed by any alert: the server is up, history needs a hand.
    history = "; ".join(alert_text(alert) for alert in history_alerts) or None
    return MenuModel(
        title=_GLYPHS.get(state, "?"),
        status_line=line,
        restart_enabled=state in _RESTARTABLE,
        history_line=history,
        sync_enabled=state is DaemonState.up,
    )


__all__ = ["MenuModel", "menu_model"]
