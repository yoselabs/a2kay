from __future__ import annotations

import json
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Literal, cast

from atomic_io import atomic_write_text
from pydantic import TypeAdapter

from a2kay.services.history.migration_notice import peek as peek_notice
from a2kay.wire.models.admin import SyncFailure

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

    from a2kay.services.history.commits import HistoryHealth

HistoryState = Literal[
    "ok", "pending", "offline", "failed", "auth", "conflict", "blocked", "format", "degraded", "no_remote", "off", "untracked", "unknown"
]


@dataclass(frozen=True)
class HistoryStatus:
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
    stopped_since: str | None = None
    failures: tuple[SyncFailure, ...] = ()
    failure_count: int = 0

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)

    @classmethod
    def from_json(cls, text: str) -> HistoryStatus:
        raw: dict[str, object] = json.loads(text)
        d = cls()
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
            stopped_since=value if isinstance(value := raw.get("stopped_since"), str) else None,
            failures=TypeAdapter(tuple[SyncFailure, ...]).validate_python(raw.get("failures", ()))[-10:],
            failure_count=value if isinstance(value := raw.get("failure_count"), int) else 0,
        )


def _texts(raw: dict[str, object], key: str) -> tuple[str, ...]:
    return tuple(cast("Iterable[str]", raw.get(key) or ()))


def read_status(path: Path) -> HistoryStatus:
    try:
        return HistoryStatus.from_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return HistoryStatus()


def read_status_for_surface(path: Path) -> HistoryStatus:
    status = read_status(path)
    notice = peek_notice(path)
    return status if notice is None else replace(status, alerts=(*status.alerts, NOTICE_ALERT + notice))


def history_alerts(state: HistoryState, health: HistoryHealth | None, offline_since: datetime | None, now: datetime) -> tuple[str, ...]:
    alerts: list[str] = []
    if state in {"auth", "conflict", "blocked", "failed"}:
        alerts.append(state)
    if state == "format":
        alerts.append(FORMAT_ALERT + ALERT_TEXT["format"])
    since = offline_since if state in {"offline", "failed"} else None
    if since is not None and now - since > timedelta(hours=24):
        alerts.append(f"{state}>24h")
    if health is not None:
        alerts.extend(
            name
            for name, present in (
                ("degraded", health.degraded),
                ("refused", bool(health.refused)),
                ("lfs_missing", health.lfs_missing),
                ("attributes_stale", health.attributes_stale),
            )
            if present
        )
    return tuple(alerts)


ALERT_TEXT = {
    "format": "this vault is in format this server cannot read; update a2kay and restart",
    "conflict": "History: the knowledge base is locked by a merge conflict — resolve the files in the vault folder, then run `a2kay sync`",
    "blocked": "History: a local file is in the way of the sync — see `a2kay admin history_status`",
    "auth": "History: the remote refused the push — check its credentials",
    "offline>24h": "History: not pushed for over a day — the remote is unreachable",
    "failed": "History: the sync is failing on this machine, not for lack of network — see `a2kay admin history_status`",
    "failed>24h": "History: not pushed for over a day — the sync keeps failing on this machine",
    "degraded": "History: commits are failing — see the logs",
    "refused": "History: files that look like secrets were kept out of history",
    "lfs_missing": "History: git-lfs is not installed — binary attachments are refused and left uncommitted; install git-lfs",
    "attributes_stale": "History: the vault's .gitattributes is out of date — run `a2kay init` in the vault",
}


FORMAT_ALERT = "format: "

NOTICE_ALERT = "notice: "


def alert_text(alert: str) -> str:
    if alert.startswith(FORMAT_ALERT):
        return ALERT_TEXT["format"]
    if alert.startswith(NOTICE_ALERT):
        return "History: vault migration completed; the owner can inspect local history for details"
    return ALERT_TEXT.get(alert, "History: sync needs attention; the owner should run `a2kay admin history_status` locally")


_STOP_STATES = frozenset({"conflict", "blocked", "auth", "format", "degraded"})
_DAY_LONG = frozenset({"offline>24h", "failed>24h"})


def sync_stopped(status: HistoryStatus) -> bool:
    return status.state in _STOP_STATES or not _DAY_LONG.isdisjoint(status.alerts)


def stop_line(path: Path) -> str | None:
    status = read_status(path)
    if not sync_stopped(status):
        return None
    reason = "; ".join(alert_text(a) for a in status.alerts) or alert_text(status.state)
    return f"STOP, the sync is failing: {reason}. Do not write or update until a person has resolved it."


def record_format_refusal(status_path: Path, problem: str) -> None:
    previous = read_status(status_path)
    status = HistoryStatus(
        state="format",
        alerts=(FORMAT_ALERT + problem,),
        last_error=problem,
        checked_at=datetime.now(UTC).isoformat(),
        failures=previous.failures,
        failure_count=previous.failure_count,
    )
    status_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(status_path, status.to_json())
