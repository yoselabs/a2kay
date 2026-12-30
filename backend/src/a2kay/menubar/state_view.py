from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from a2kay.core.ports import DEFAULT_PORT
from a2kay.owner.daemon import DaemonState
from a2kay.services.history.sync import alert_text

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.owner.clients import ClientStatus

_SKEW_LINE = "Code changed since start — Restart to load"

_GLYPHS = {
    DaemonState.idle: "○",
    DaemonState.starting: "◐",
    DaemonState.up: "●",
    DaemonState.unresponsive: "⊘",
    DaemonState.down: "⚠",
    DaemonState.skewed: "⇡",
    DaemonState.conflict: "⛔",
    DaemonState.stopping: "◌",
}

_RESTARTABLE = frozenset(
    {DaemonState.starting, DaemonState.up, DaemonState.unresponsive, DaemonState.down, DaemonState.skewed, DaemonState.conflict}
)

_STOPPING_ALERTS = frozenset({"conflict", "blocked", "auth", "degraded", "offline>24h", "failed>24h"})


@dataclass(frozen=True)
class MenuModel:
    """What the menu-bar shell renders for one daemon snapshot."""

    title: str
    status_line: str
    restart_enabled: bool
    history_line: str | None = None
    sync_enabled: bool = False
    skew_line: str | None = None
    vault_line: str = "Vault: —"
    inbox_line: str = "Inbox: off"
    client_lines: tuple[str, ...] = ()
    ui_enabled: bool = False


_MENU_WARNING_CHARS = 160


def _short(text: str) -> str:
    return text if len(text) <= _MENU_WARNING_CHARS else text[: _MENU_WARNING_CHARS - 1] + "…"


def menu_model(
    state: DaemonState,
    *,
    instance: str = "default",
    port: int = DEFAULT_PORT,
    version: str | None = None,
    reason: str | None = None,
    history_alerts: tuple[str, ...] = (),
    job_warnings: tuple[str, ...] = (),
    vault: Path | None = None,
    storage: str = "git",
    inbox: Path | None = None,
    home: Path | None = None,
    clients: tuple[ClientStatus, ...] = (),
) -> MenuModel:
    line = " · ".join((instance, str(state), version or "—", f":{port}"))
    if reason and state in (DaemonState.down, DaemonState.conflict):
        line += f" — {reason}"
    if state is DaemonState.conflict:
        line += " — quit it, then Restart"
    if reason and state is DaemonState.starting:
        line += f" — {reason}"
    if state is DaemonState.unresponsive:
        line += " — not answering" + (f": {reason}" if reason else "")
    history = "; ".join([*(alert_text(alert) for alert in history_alerts), *(_short(w) for w in job_warnings)]) or None
    return MenuModel(
        title="⛔"
        if state in {DaemonState.up, DaemonState.skewed} and any(a in _STOPPING_ALERTS or a.startswith("format: ") for a in history_alerts)
        else _GLYPHS.get(state, "?"),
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
    if path is None:
        return "—"
    if home is not None and path.is_relative_to(home):
        return f"~/{path.relative_to(home)}"
    return str(path)


__all__ = ["MenuModel", "menu_model"]
