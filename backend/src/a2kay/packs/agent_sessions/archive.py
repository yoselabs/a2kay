from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from any_work import Failure, Item, Kind, Status, Work

from a2kay.packs.agent_sessions.bundle import build_snapshot
from a2kay.packs.agent_sessions.facts import extract_facts, facts_json
from a2kay.packs.agent_sessions.markers import Marker, put_facts, put_marker, snapshot_key

if TYPE_CHECKING:
    from any_objectstore import ObjectStore

    from a2kay.packs.agent_sessions.discover import Session

_KIND = "snapshot"
_MAX_CONSECUTIVE_FAILURES = 5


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
    failed: int = 0
    facts_failed: int = 0
    bytes_uploaded: int = 0
    remaining: int = 0


def _put_facts(store: ObjectStore, session: Session, sha256: str) -> bool:
    try:
        put_facts(store, session.key, sha256, facts_json(extract_facts(session)))
    except Exception:  # noqa: BLE001
        return False
    return True


def archive_key(session: Session) -> str:
    return f"{session.key}@{session.fingerprint}"


def run_archive(sessions: list[Session], *, store: ObjectStore, state_dir: Path, batch: int) -> Report:
    state_dir.mkdir(parents=True, exist_ok=True)
    work = Work(state_dir / "work.db", state_dir / "leases")
    by_key = {archive_key(s): s for s in sessions}
    enqueued = work.enqueue(Item(key, kind=_KIND, payload={"session": s.key}, priority=-int(s.mtime)) for key, s in by_key.items())
    report = Report(scanned=len(sessions), already_archived=enqueued.states.get("done", 0))
    scratch = Path(tempfile.mkdtemp(prefix="snapshots-", dir=state_dir))
    streak = 0
    failures: list[Exception] = []
    try:
        attempted = 0
        while attempted < batch and (claimed := work.claim(_KIND)) is not None:
            session = by_key.get(claimed.key)
            if session is None:
                claimed.finish(Failure(Kind.PERMANENT, "superseded or gone since it was queued"))
                continue
            attempted += 1
            with claimed:
                try:
                    snapshot = build_snapshot(session, scratch)
                    report.built += 1
                    stored = store.put(snapshot_key(snapshot.sha256), snapshot.path, sha256=snapshot.sha256)
                    put_marker(store, Marker(session.key, snapshot.sha256, snapshot.size, session.files[0].size))
                    report.facts_failed += not _put_facts(store, session, snapshot.sha256)
                except Exception as exc:
                    failures.append(exc)
                    claimed.finish(Failure(Kind.TRANSIENT, f"{type(exc).__name__}: {exc}"))
                    report.failed += 1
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
                if stored.created:
                    report.uploaded += 1
                    report.bytes_uploaded += stored.size
                else:
                    report.in_store += 1
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    report.remaining = work.progress().by_kind.get(_KIND, {}).get(Status.PENDING, 0)
    return report
