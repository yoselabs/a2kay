from __future__ import annotations

import shutil
import sqlite3
import tempfile
import time
from contextlib import ExitStack, closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from any_work import Exponential, Failure, Item, Kind, State, Status, Work

from a2kay.packs.agent_sessions.bundle import build_snapshot
from a2kay.packs.agent_sessions.facts import extract_facts, facts_json
from a2kay.packs.agent_sessions.markers import Marker, put_facts, put_marker, snapshot_key

if TYPE_CHECKING:
    from collections.abc import Callable

    from any_objectstore import ObjectStore

    from a2kay.packs.agent_sessions.discover import Session

_KIND = "snapshot"
_MAX_CONSECUTIVE_FAILURES = 5
_BLOCKED_AFTER = 5
_SUPERSEDED = "superseded or gone since it was queued"


@dataclass
class ArchiveRuntime:
    unavailable_machines: set[str] = field(default_factory=set)
    clock: Callable[[], float] = time.time


class _ArchiveRetry:
    def delay(self, failed: int, rand: Callable[[], float]) -> float | None:
        return 86400.0 if failed >= _BLOCKED_AFTER else Exponential().delay(failed, rand)


class ArchiveAbortedError(RuntimeError):
    def __init__(self, message: str, exceptions: list[Exception]) -> None:
        super().__init__(message)
        self.exceptions = tuple(exceptions)


@dataclass
class Report:
    scanned: int = 0
    already_archived: int = 0
    built: int = 0
    uploaded: int = 0
    in_store: int = 0
    retrying: int = 0
    blocked: int = 0
    facts_failed: int = 0
    bytes_uploaded: int = 0
    remaining: int = 0
    recovered: int = 0
    recovery_left: dict[str, int] = field(default_factory=dict)


def _put_facts(store: ObjectStore, session: Session, sha256: str) -> bool:
    try:
        put_facts(store, session.key, sha256, facts_json(extract_facts(session)))
    except Exception:  # noqa: BLE001
        return False
    return True


def archive_key(session: Session) -> str:
    return f"{session.key}@{session.fingerprint}"


def _dropped_rows(work: Work, sessions: dict[str, Session], unavailable_machines: set[str]) -> tuple[list[str], dict[str, int]]:
    rows = work.rows(_KIND)
    done: dict[str, tuple[int, int]] = {}
    for order, row in enumerate(rows):
        if row.state == State.DONE:
            session_key = row.key.rsplit("@", 1)[0]
            version = (row.priority, -order)
            done[session_key] = min(done.get(session_key, version), version)
    recover: list[str] = []
    left: dict[str, int] = {}
    for order, row in enumerate(rows):
        if row.state not in {State.PERMANENT, State.QUARANTINED}:
            continue
        session_key = row.key.rsplit("@", 1)[0]
        machine = session_key.rsplit("/", 1)[0] if "/" in session_key else ""
        if machine in unavailable_machines:
            reason = "source_unreadable"
        elif row.state == State.PERMANENT and row.last_error != _SUPERSEDED:
            reason = "retired_for_another_cause"
        elif session_key in done and done[session_key] < (row.priority, -order):
            reason = "newer_version_archived"
        elif row.key not in sessions:
            reason = "not_current_on_disk"
        else:
            recover.append(row.key)
            continue
        left[reason] = left.get(reason, 0) + 1
    return recover, left


def _recover_discovered(work: Work, sessions: dict[str, Session], db: Path, unavailable_machines: set[str]) -> int:
    recover, _ = _dropped_rows(work, sessions, unavailable_machines)
    if recover:
        with closing(sqlite3.connect(db)) as connection, connection:
            updated = connection.executemany(
                "UPDATE work SET status = 'pending', next_try_at = ? WHERE key = ? AND kind = 'snapshot' "
                "AND (status = 'quarantined' OR (status = 'permanent' AND last_error = ?))",
                [(work.clock(), key, _SUPERSEDED) for key in recover],
            )
            return updated.rowcount
    return 0


def run_archive(
    sessions: list[Session],
    *,
    store: ObjectStore,
    state_dir: Path,
    batch: int,
    runtime: ArchiveRuntime | None = None,
) -> Report:
    state_dir.mkdir(parents=True, exist_ok=True)
    runtime = runtime or ArchiveRuntime()
    work = Work(state_dir / "work.db", state_dir / "leases", kind_retry={_KIND: _ArchiveRetry()}, clock=runtime.clock)
    by_key = {archive_key(s): s for s in sessions}
    unavailable_machines = runtime.unavailable_machines
    report = Report(scanned=len(sessions))
    report.recovered = _recover_discovered(work, by_key, state_dir / "work.db", unavailable_machines)
    enqueued = work.enqueue(Item(key, kind=_KIND, payload={"session": s.key}, priority=-int(s.mtime)) for key, s in by_key.items())
    report.already_archived = enqueued.states.get("done", 0)
    scratch = Path(tempfile.mkdtemp(prefix="snapshots-", dir=state_dir))
    streak = 0
    failures: list[Exception] = []
    deferred = ExitStack()
    try:
        attempted = 0
        while attempted < batch and (claimed := work.claim(_KIND)) is not None:
            session = by_key.get(claimed.key)
            if session is None:
                if not unavailable_machines:
                    claimed.finish(Failure(Kind.PERMANENT, _SUPERSEDED))
                else:
                    deferred.enter_context(claimed)
                continue
            attempted += 1
            with claimed:
                try:
                    _archive_snapshot(session, store, scratch, report)
                except Exception as exc:
                    failures.append(exc)
                    claimed.finish(Failure(Kind.TRANSIENT, f"{type(exc).__name__}: {exc}"))
                    report.retrying += 1
                    streak += 1
                    if streak >= _MAX_CONSECUTIVE_FAILURES:
                        msg = f"{streak} snapshots in a row failed; last: {type(exc).__name__}: {exc}"
                        raise ArchiveAbortedError(msg, failures) from exc
                    continue
                finally:
                    shutil.rmtree(scratch, ignore_errors=True)
                    scratch.mkdir(parents=True, exist_ok=True)
                streak = 0
                claimed.finish()
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
        deferred.close()
        report.remaining = work.progress().by_kind.get(_KIND, {}).get(Status.PENDING, 0)
        report.blocked = sum(row.key in by_key and row.kind == _KIND and row.attempts >= _BLOCKED_AFTER for row in work.retry_view())
        _, report.recovery_left = _dropped_rows(work, by_key, unavailable_machines)
        work.close()
    return report


def _archive_snapshot(session: Session, store: ObjectStore, scratch: Path, report: Report) -> None:
    snapshot = build_snapshot(session, scratch)
    report.built += 1
    stored = store.put(snapshot_key(snapshot.sha256), snapshot.path, sha256=snapshot.sha256)
    put_marker(store, Marker(session.key, snapshot.sha256, snapshot.size, session.files[0].size))
    report.facts_failed += not _put_facts(store, session, snapshot.sha256)
    if stored.created:
        report.uploaded += 1
        report.bytes_uploaded += stored.size
    else:
        report.in_store += 1
