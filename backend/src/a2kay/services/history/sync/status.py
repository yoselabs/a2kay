"""The sync's status file: its shape, how it is read, and what each alert says (D18).

The state is written to a small JSON file in the instance's derived root (never the vault), because the
processes that report it are not the serve process that holds it.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Literal, cast

from atomic_io import atomic_write_text

from a2kay.services.history.migration_notice import peek as peek_notice

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

HistoryState = Literal[
    "ok", "pending", "offline", "auth", "conflict", "blocked", "format", "degraded", "no_remote", "off", "untracked", "unknown"
]


@dataclass(frozen=True)
class HistoryStatus:
    """One snapshot of history's health, as the operator surfaces show it."""

    state: HistoryState = "unknown"
    alerts: tuple[str, ...] = ()
    unpushed: int = 0
    unpushed_since: str | None = None
    conflicted: tuple[str, ...] = ()
    merge: str | None = None
    last_error: str | None = None
    degraded: bool = False
    refused: tuple[str, ...] = ()
    checked_at: str | None = None
    synced_at: str | None = None

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)

    @classmethod
    def from_json(cls, text: str) -> HistoryStatus:
        raw: dict[str, object] = json.loads(text)
        d = cls()
        # The file's shape is this dataclass's own: a key it does not know is dropped, one it lacks is the default.
        return cls(
            state=cast("HistoryState", raw.get("state", d.state)),
            alerts=_texts(raw, "alerts"),
            unpushed=cast("int", raw.get("unpushed", d.unpushed)),
            unpushed_since=cast("str | None", raw.get("unpushed_since", d.unpushed_since)),
            conflicted=_texts(raw, "conflicted"),
            merge=cast("str | None", raw.get("merge", d.merge)),
            last_error=cast("str | None", raw.get("last_error", d.last_error)),
            degraded=cast("bool", raw.get("degraded", d.degraded)),
            refused=_texts(raw, "refused"),
            checked_at=cast("str | None", raw.get("checked_at", d.checked_at)),
            synced_at=cast("str | None", raw.get("synced_at", d.synced_at)),
        )


def _texts(raw: dict[str, object], key: str) -> tuple[str, ...]:
    """The list a status file holds under ``key`` as a tuple; none is empty."""
    return tuple(cast("Iterable[str]", raw.get(key) or ()))


def read_status(path: Path) -> HistoryStatus:
    """The last status the serve process wrote, or ``unknown`` when there is none."""
    try:
        return HistoryStatus.from_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return HistoryStatus()


def read_status_for_surface(path: Path) -> HistoryStatus:
    """What an operator surface shows: the last status, plus the unread migration notice as one more alert."""
    status = read_status(path)
    notice = peek_notice(path)
    return status if notice is None else replace(status, alerts=(*status.alerts, NOTICE_ALERT + notice))


# Each alert in plain words, with what to do (D18). Shared by every operator surface.
ALERT_TEXT = {
    "conflict": "History: the knowledge base is locked by a merge conflict — resolve the files in the vault folder, then run `a2kay sync`",
    "blocked": "History: a local file is in the way of the sync — see `a2kay admin history_status`",
    "auth": "History: the remote refused the push — check its credentials",
    "offline>24h": "History: not pushed for over a day — the remote is unreachable",
    "degraded": "History: commits are failing — see the logs",
    "refused": "History: files that look like secrets were kept out of history",
    "lfs_missing": "History: git-lfs is not installed — binary attachments are refused and left uncommitted; install git-lfs",
    "attributes_stale": "History: the vault's .gitattributes is out of date — run `a2kay init` in the vault",
}


#: An alert that carries its own sentence: ``format: <what is wrong and what to do>``.
FORMAT_ALERT = "format: "

#: An alert that is the unread notice of an automatic migration: ``notice: <the sentence>``.
NOTICE_ALERT = "notice: "


def alert_text(alert: str) -> str:
    if alert.startswith(FORMAT_ALERT):
        return alert.removeprefix(FORMAT_ALERT)
    if alert.startswith(NOTICE_ALERT):
        return alert.removeprefix(NOTICE_ALERT)
    return ALERT_TEXT.get(alert, f"History: {alert}")


#: The states in which what is written here may never reach the other machine.
_STOP_STATES = frozenset({"conflict", "blocked", "auth", "format", "degraded"})


def stop_line(path: Path) -> str | None:
    """The line every tool result carries while the sync is stopped, or ``None`` when it is not (ADR 0090).

    A stop line, not advice: an agent that writes now adds to a history that does not reach the other machine, and the
    two writers meet later with copies. The 12 days of 2026-11 sat in this file and nobody read it."""
    status = read_status(path)
    if status.state not in _STOP_STATES and "offline>24h" not in status.alerts:
        return None
    reason = "; ".join(alert_text(a) for a in status.alerts) or alert_text(status.state)
    return f"STOP, the sync is failing: {reason}. Do not write or update until a person has resolved it."


def record_format_refusal(status_path: Path, problem: str) -> None:
    """Write the status a refused vault shows on every operator surface: state ``format`` and the alert.

    The serve process calls it when it will not start on the vault, so ``a2kay status`` and the menu bar say why.
    """
    status = HistoryStatus(state="format", alerts=(FORMAT_ALERT + problem,), last_error=problem, checked_at=datetime.now(UTC).isoformat())
    status_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(status_path, status.to_json())
