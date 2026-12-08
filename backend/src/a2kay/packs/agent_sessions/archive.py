"""One archive run: snapshot what changed, put it into the store, remember what is done.

The ledger is shelf ``any-work``, one row per session state: key ``<session key>@<fingerprint>``. The fingerprint is
cheap (file sizes and times), so an unchanged session costs one row lookup and no byte is read; a session that grew has
another fingerprint and so a new row, and builds a new object. The object store is the truth: ``put`` is
put-if-absent by hash, so a lost or stale ledger only costs rebuilding, never a duplicate or a missing object.
A killed run leaves its rows pending (the claim is a flock the dead process drops) and the next run takes them first.
"""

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
#: A run that fails this many snapshots in a row is not meeting bad files, it is meeting a dead store: stop and say so.
_MAX_CONSECUTIVE_FAILURES = 5


class ArchiveAbortedError(RuntimeError):
    """The store (or the disk) refused several snapshots in a row."""


@dataclass
class Report:
    scanned: int = 0  # sessions found on the machine
    already_archived: int = 0  # of those, states a previous run finished
    built: int = 0  # snapshots built this run
    uploaded: int = 0  # new objects in the store
    in_store: int = 0  # built, but the store already held the very object
    failed: int = 0
    facts_failed: int = 0  # snapshots stored whose facts could not be read or written: they are never a reason to fail the snapshot
    bytes_uploaded: int = 0
    remaining: int = 0  # rows still pending after this run: the backlog


def _put_facts(store: ObjectStore, session: Session, sha256: str) -> bool:
    try:
        put_facts(store, session.key, sha256, facts_json(extract_facts(session)))
    except Exception:  # noqa: BLE001 - facts are the analysis copy; the snapshot beside them is the data, and it is already safe
        return False
    return True


def archive_key(session: Session) -> str:
    """The ledger key of one session state: the same key says "archived" to the entity importer."""
    return f"{session.key}@{session.fingerprint}"


def run_archive(sessions: list[Session], *, store: ObjectStore, state_dir: Path, batch: int) -> Report:
    """Archive up to ``batch`` session states, newest first. Safe to repeat and to kill."""
    state_dir.mkdir(parents=True, exist_ok=True)
    work = Work(state_dir / "work.db", state_dir / "leases")
    by_key = {archive_key(s): s for s in sessions}
    enqueued = work.enqueue(Item(key, kind=_KIND, payload={"session": s.key}, priority=-int(s.mtime)) for key, s in by_key.items())
    report = Report(scanned=len(sessions), already_archived=enqueued.states.get("done", 0))
    scratch = Path(tempfile.mkdtemp(prefix="snapshots-", dir=state_dir))
    streak = 0
    try:
        attempted = 0
        while attempted < batch and (claimed := work.claim(_KIND)) is not None:
            session = by_key.get(claimed.key)
            if session is None:  # the session grew (a newer key exists) or is gone: this state can never be built again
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
                except Exception as exc:  # any one snapshot failing is a row's failure; the streak guard stops a dead store
                    claimed.finish(Failure(Kind.TRANSIENT, f"{type(exc).__name__}: {exc}"))
                    report.failed += 1
                    streak += 1
                    if streak >= _MAX_CONSECUTIVE_FAILURES:
                        msg = f"{streak} snapshots in a row failed; last: {type(exc).__name__}: {exc}"
                        raise ArchiveAbortedError(msg) from exc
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
